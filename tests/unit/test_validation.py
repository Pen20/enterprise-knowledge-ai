"""Tests for corpus validation and the completeness rule."""

from __future__ import annotations

from enterprise_knowledge.ingestion.eu_ai_act.models import FailureRecord
from enterprise_knowledge.ingestion.eu_ai_act.pipeline import InventoryEntry
from enterprise_knowledge.ingestion.eu_ai_act.validation import (
    render_report,
    validate_corpus,
)


def entry(slug, unit_type="article", title="t"):
    return InventoryEntry(
        unit_type=unit_type,
        title=title,
        source_url=f"https://ai-act-service-desk.ec.europa.eu/en/ai-act/{slug}",
    )


def failure(slug, unit_type="article"):
    return FailureRecord(
        unit_id=slug, unit_type=unit_type, source_url="u",
        error_type="FetchError", error_message="boom", http_status=503,
        attempts=5, failed_at="2026-11-10T00:00:00Z",
    )


def check(report, name):
    found = [c for c in report.checks if c.name == name]
    assert found, f"no check named {name}"
    return found[0]


# --- the acceptance criterion ----------------------------------------
def test_unextracted_entry_is_a_failure(parse):
    """An inventory entry with neither record nor failure fails the check."""
    report = validate_corpus(
        [entry("article-1"), entry("article-6")], [parse("article-1")], []
    )
    accounted = check(report, "every_inventory_entry_accounted_for")
    assert accounted.severity == "fail"
    assert accounted.offenders == ["article-6"]
    assert report.is_complete is False


def test_recorded_failure_satisfies_accounting_but_not_completeness(parse):
    """A documented failure is accounted for, yet blocks completeness."""
    report = validate_corpus(
        [entry("article-1"), entry("article-6")],
        [parse("article-1")],
        [failure("article-6")],
    )
    assert check(
        report, "every_inventory_entry_accounted_for"
    ).severity == "pass"
    assert check(report, "no_unresolved_failures").severity == "fail"
    assert report.failed_total == 1
    assert report.is_complete is False


def test_corpus_is_not_complete_while_counts_fall_short(parse):
    report = validate_corpus([entry("article-1")], [parse("article-1")], [])
    # Per-type counts are checked against the full expected corpus.
    assert check(report, "count_article").severity == "fail"
    assert report.is_complete is False


def test_duplicate_records_are_detected(parse):
    provision = parse("article-1")
    report = validate_corpus([entry("article-1")], [provision, provision], [])
    assert check(report, "no_duplicate_records").severity == "fail"


def test_record_outside_inventory_is_detected(parse):
    report = validate_corpus([entry("article-6")], [parse("article-1")], [])
    assert check(report, "no_records_outside_inventory").severity == "fail"


def test_resolved_failure_is_a_warning_not_a_failure(parse):
    """Re-running after a transient error leaves a stale failure row."""
    report = validate_corpus(
        [entry("article-1")], [parse("article-1")], [failure("article-1")]
    )
    assert check(
        report, "no_slug_both_extracted_and_failed"
    ).severity == "warn"
    assert check(report, "no_unresolved_failures").severity == "pass"
    assert report.failed_total == 0


# --- content integrity ------------------------------------------------
def test_tampered_checksum_is_detected(parse):
    provision = parse("article-1")
    provision.text_sha256 = "0" * 64
    report = validate_corpus([entry("article-1")], [provision], [])
    assert check(report, "text_sha256_matches").severity == "fail"


def test_summary_leak_is_detected(parse):
    provision = parse("article-1")
    provision.text = "Summary An AI system is considered high-risk"
    report = validate_corpus([entry("article-1")], [provision], [])
    assert check(report, "no_website_summary_in_text").severity == "fail"


def test_badge_as_source_text_is_detected(parse):
    provision = parse("article-1")
    provision.blocks[0].text = "AMENDED"
    report = validate_corpus([entry("article-1")], [provision], [])
    assert check(
        report, "no_amendment_badge_in_source_text"
    ).severity == "fail"


def test_empty_text_is_detected(parse):
    provision = parse("article-1")
    provision.text = "   "
    report = validate_corpus([entry("article-1")], [provision], [])
    assert check(report, "no_empty_text").severity == "fail"


def test_inconsistent_block_counters_are_detected(parse):
    provision = parse("article-1")
    provision.block_count = 999
    report = validate_corpus([entry("article-1")], [provision], [])
    assert check(report, "block_counts_consistent").severity == "fail"


def test_unit_type_mismatch_is_detected(parse):
    report = validate_corpus(
        [entry("article-1", unit_type="annex")], [parse("article-1")], []
    )
    assert check(report, "unit_type_matches_inventory").severity == "fail"


def test_title_mismatch_is_a_warning(parse):
    provision = parse("article-1", inventory_title="Wrong title")
    report = validate_corpus(
        [entry("article-1", title="Wrong title")], [provision], []
    )
    assert check(report, "title_matches_inventory").severity == "warn"


def test_unverified_source_version_is_a_warning_not_a_failure(parse):
    """Honest reporting: unverified is flagged, but does not fake a pass."""
    report = validate_corpus([entry("article-1")], [parse("article-1")], [])
    version_check = check(report, "source_version_verified")
    assert version_check.severity == "warn"
    assert "no consolidation date" in version_check.detail


def test_provenance_check_passes_on_real_records(parse):
    report = validate_corpus([entry("article-1")], [parse("article-1")], [])
    assert check(report, "provenance_present").severity == "pass"


# --- reporting --------------------------------------------------------
def test_report_states_incompleteness_prominently(parse):
    report = validate_corpus(
        [entry("article-1"), entry("article-6")],
        [parse("article-1")],
        [failure("article-6")],
    )
    text = render_report(report, [parse("article-1")], [failure("article-6")])
    assert "NOT COMPLETE" in text
    assert "not declared complete" in text
    assert "article-6" in text
    assert "FAIL" in text


def test_report_lists_failures_and_version_caveat(parse):
    report = validate_corpus([entry("article-1")], [parse("article-1")], [])
    text = render_report(report, [parse("article-1")], [])
    assert "## Source version" in text
    assert "unverified" in text
    assert "## Amendment overlay" in text


def test_report_is_renderable_with_no_data():
    report = validate_corpus([], [], [])
    text = render_report(report, [], [])
    assert "completeness report" in text
