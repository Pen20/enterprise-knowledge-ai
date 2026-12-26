"""Tests for resumability, crash safety and run orchestration."""

from __future__ import annotations

import json

import pytest

from enterprise_knowledge.ingestion.eu_ai_act.checkpoint import (
    CheckpointStore,
)
from enterprise_knowledge.ingestion.eu_ai_act.fetcher import (
    Fetcher,
    FetchError,
    FetchPolicy,
)
from enterprise_knowledge.ingestion.eu_ai_act.models import FailureRecord
from enterprise_knowledge.ingestion.eu_ai_act.pipeline import (
    InventoryEntry,
    load_inventory,
    run_extraction,
    select_entries,
)


@pytest.fixture
def store(tmp_path):
    return CheckpointStore(tmp_path / "dataset")


class StubFetcher(Fetcher):
    """Serves fixture bytes per slug; raises for slugs marked to fail."""

    def __init__(self, pages: dict[str, bytes], failures=()):
        super().__init__(policy=FetchPolicy(min_interval=0.0, jitter=0.0))
        self.pages = pages
        self.failures = set(failures)
        self.fetched: list[str] = []

    def fetch(self, slug):  # type: ignore[override]
        self.fetched.append(slug)
        if slug in self.failures:
            raise FetchError(f"boom {slug}", status=503, attempts=5)
        from enterprise_knowledge.ingestion.eu_ai_act.fetcher import (
            FetchResult,
        )
        return FetchResult(
            content=self.pages[slug],
            status=200,
            etag='"stub"',
            last_modified=None,
            attempts=1,
        )


def entry(slug, unit_type="article", title="t"):
    return InventoryEntry(
        unit_type=unit_type,
        title=title,
        source_url=f"https://ai-act-service-desk.ec.europa.eu/en/ai-act/{slug}",
    )


# --- inventory --------------------------------------------------------
def test_real_inventory_loads_with_expected_shape():
    inventory = load_inventory()
    assert len(inventory) == 313
    counts: dict[str, int] = {}
    for item in inventory:
        counts[item.unit_type] = counts.get(item.unit_type, 0) + 1
    assert counts == {"article": 119, "recital": 180, "annex": 14}
    assert len({i.slug for i in inventory}) == 313


def test_slug_is_derived_from_url():
    assert entry("annex-3").slug == "annex-3"


def test_duplicate_inventory_slug_is_rejected(tmp_path):
    path = tmp_path / "dup.json"
    path.write_text(
        json.dumps(
            [
                {"unit_type": "article", "title": "a",
                 "source_url": "https://x/en/ai-act/article-1"},
                {"unit_type": "article", "title": "b",
                 "source_url": "https://x/en/ai-act/article-1"},
            ]
        )
    )
    with pytest.raises(ValueError, match="Duplicate slug"):
        load_inventory(path)


def test_select_entries_filters():
    entries = [entry("article-1"), entry("annex-1", "annex"),
               entry("recital-1", "recital")]
    assert len(select_entries(entries, unit_types=["annex"])) == 1
    assert len(select_entries(entries, only=["article-1"])) == 1
    assert len(select_entries(entries, limit=2)) == 2


# --- checkpoint persistence ------------------------------------------
def test_records_round_trip(store, load_fixture, parse):
    provision = parse("article-1")
    store.append_provision(provision)
    reloaded = store.load_provisions()
    assert len(reloaded) == 1
    assert reloaded[0].unit_id == "article-1"
    assert reloaded[0].text == provision.text
    assert reloaded[0].text_sha256 == provision.text_sha256
    assert reloaded[0].blocks[0].text == provision.blocks[0].text


def test_truncated_final_line_is_ignored(store, parse):
    """A crash mid-write must not corrupt the dataset on reload."""
    store.append_provision(parse("article-1"))
    with store.provisions_path.open("a", encoding="utf-8") as handle:
        handle.write('{"unit_id": "article-6", "text": "trunc')
    assert store.completed_slugs() == {"article-1"}
    assert len(store.load_provisions()) == 1


def test_state_is_written_atomically(store):
    store.write_state({"extracted": 1})
    assert json.loads(store.state_path.read_text())["extracted"] == 1
    store.write_state({"extracted": 2})
    assert json.loads(store.state_path.read_text())["extracted"] == 2
    assert not list(store.directory.glob("*.tmp"))


def test_failures_round_trip(store):
    store.append_failure(
        FailureRecord(
            unit_id="article-7", unit_type="article", source_url="u",
            error_type="FetchError", error_message="boom", http_status=503,
            attempts=5, failed_at="2026-11-10T00:00:00Z",
        )
    )
    assert store.failed_slugs() == {"article-7"}
    assert store.load_failures()[0].http_status == 503


def test_reset_removes_outputs(store, parse):
    store.append_provision(parse("article-1"))
    store.write_state({"a": 1})
    store.reset()
    assert store.completed_slugs() == set()
    assert not store.state_path.exists()


# --- orchestration ----------------------------------------------------
def test_run_extracts_and_records_state(store, load_fixture):
    pages = {s: load_fixture(s) for s in ("article-1", "annex-1")}
    fetcher = StubFetcher(pages)
    summary = run_extraction(
        [entry("article-1"), entry("annex-1", "annex")], store, fetcher
    )
    assert summary.extracted == 2
    assert summary.failed == 0
    assert store.completed_slugs() == {"article-1", "annex-1"}
    assert store.read_state()["extracted"] == 2


def test_failures_are_recorded_not_dropped(store, load_fixture):
    """The acceptance criterion depends on this."""
    pages = {"article-1": load_fixture("article-1")}
    fetcher = StubFetcher(pages, failures=["annex-1"])
    summary = run_extraction(
        [entry("article-1"), entry("annex-1", "annex")], store, fetcher
    )
    assert summary.extracted == 1
    assert summary.failed == 1
    assert store.failed_slugs() == {"annex-1"}
    failure = store.load_failures()[0]
    assert failure.error_type == "FetchError"
    assert failure.http_status == 503
    assert failure.attempts == 5


def test_parse_errors_are_recorded_as_failures(store):
    fetcher = StubFetcher({"article-1": b"<html><body>no article</body></html>"})
    summary = run_extraction([entry("article-1")], store, fetcher)
    assert summary.failed == 1
    assert store.load_failures()[0].error_type == "ParseError"


def test_resume_skips_completed_and_refetches_nothing(store, load_fixture):
    pages = {s: load_fixture(s) for s in ("article-1", "annex-1")}
    entries = [entry("article-1"), entry("annex-1", "annex")]

    first = StubFetcher(pages)
    run_extraction([entries[0]], store, first)
    assert first.fetched == ["article-1"]

    second = StubFetcher(pages)
    summary = run_extraction(entries, store, second)
    assert second.fetched == ["annex-1"], "completed unit was re-fetched"
    assert summary.skipped == 1
    assert summary.extracted == 1
    assert store.completed_slugs() == {"article-1", "annex-1"}


def test_no_resume_refetches_everything(store, load_fixture):
    pages = {"article-1": load_fixture("article-1")}
    run_extraction([entry("article-1")], store, StubFetcher(pages))
    again = StubFetcher(pages)
    run_extraction([entry("article-1")], store, again, resume=False)
    assert again.fetched == ["article-1"]


def test_inventory_title_is_passed_through(store, load_fixture):
    fetcher = StubFetcher({"article-1": load_fixture("article-1")})
    run_extraction(
        [entry("article-1", title="Article 1: Subject matter'")],
        store,
        fetcher,
    )
    provision = store.load_provisions()[0]
    assert provision.inventory_title == "Article 1: Subject matter'"
    assert not any("differs from inventory" in w for w in provision.warnings)
