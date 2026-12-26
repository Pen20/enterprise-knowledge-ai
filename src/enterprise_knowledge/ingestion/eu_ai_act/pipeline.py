"""Orchestration: inventory -> fetch -> parse -> checkpointed dataset.

The pipeline never drops a unit. Every inventory entry ends as either a
Provision record or a FailureRecord, which is what makes the completeness
check in :mod:`validation` meaningful.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .checkpoint import CheckpointStore
from .fetcher import Fetcher, FetchError
from .models import PARSER_VERSION, FailureRecord, UnitType
from .parser import ParseError, parse_provision

DEFAULT_INVENTORY = Path("data/manifests/eu_act_links.json")
DEFAULT_OUTPUT_DIR = Path("data/processed/eu_ai_act")


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class InventoryEntry:
    """One entry of the provision inventory manifest."""

    unit_type: UnitType
    title: str
    source_url: str

    @property
    def slug(self) -> str:
        return self.source_url.rstrip("/").rsplit("/", 1)[-1]


def load_inventory(path: Path = DEFAULT_INVENTORY) -> list[InventoryEntry]:
    """Load and validate the inventory manifest.

    Raises ValueError on a duplicate slug, since the inventory is the
    completeness oracle for the whole run and must be unambiguous.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = [
        InventoryEntry(
            unit_type=item["unit_type"],
            title=item["title"],
            source_url=item["source_url"],
        )
        for item in raw
    ]
    seen: dict[str, InventoryEntry] = {}
    for entry in entries:
        if entry.slug in seen:
            raise ValueError(f"Duplicate slug in inventory: {entry.slug!r}")
        seen[entry.slug] = entry
    return entries


@dataclass(slots=True)
class RunSummary:
    requested: int
    extracted: int
    failed: int
    skipped: int

    def as_dict(self) -> dict[str, int]:
        return {
            "requested": self.requested,
            "extracted": self.extracted,
            "failed": self.failed,
            "skipped": self.skipped,
        }


def select_entries(
    entries: Sequence[InventoryEntry],
    *,
    only: Iterable[str] | None = None,
    unit_types: Iterable[str] | None = None,
    limit: int | None = None,
) -> list[InventoryEntry]:
    """Apply CLI filters to the inventory, preserving manifest order."""
    selected = list(entries)
    if unit_types is not None:
        wanted = set(unit_types)
        selected = [e for e in selected if e.unit_type in wanted]
    if only is not None:
        wanted_slugs = set(only)
        selected = [e for e in selected if e.slug in wanted_slugs]
    if limit is not None:
        selected = selected[:limit]
    return selected


def run_extraction(
    entries: Sequence[InventoryEntry],
    store: CheckpointStore,
    fetcher: Fetcher,
    *,
    resume: bool = True,
    progress: Callable[[str], None] | None = None,
) -> RunSummary:
    """Extract ``entries`` into ``store``, resuming by default.

    A unit already present in the dataset is skipped when resuming. A unit
    that previously failed is retried, because failures are usually transient.
    """
    already_done = store.completed_slugs() if resume else set()

    extracted = failed = skipped = 0
    started_at = _utc_now()

    def report(message: str) -> None:
        if progress is not None:
            progress(message)

    for position, entry in enumerate(entries, start=1):
        if entry.slug in already_done:
            skipped += 1
            continue

        prefix = f"[{position}/{len(entries)}] {entry.slug}"
        try:
            result = fetcher.fetch(entry.slug)
            provision = parse_provision(
                result.content,
                slug=entry.slug,
                source_url=entry.source_url,
                retrieved_at=_utc_now(),
                http_status=result.status,
                http_etag=result.etag,
                http_last_modified=result.last_modified,
                inventory_title=entry.title,
            )
        except (FetchError, ParseError) as exc:
            status = getattr(exc, "status", None)
            attempts = getattr(exc, "attempts", 1)
            store.append_failure(
                FailureRecord(
                    unit_id=entry.slug,
                    unit_type=entry.unit_type,
                    source_url=entry.source_url,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    http_status=status,
                    attempts=attempts,
                    failed_at=_utc_now(),
                )
            )
            failed += 1
            report(f"{prefix} FAILED {type(exc).__name__}: {exc}")
        else:
            store.append_provision(provision)
            extracted += 1
            note = (
                f" warnings={len(provision.warnings)}"
                if provision.warnings
                else ""
            )
            report(
                f"{prefix} ok blocks={provision.block_count} "
                f"chars={len(provision.text)}{note}"
            )

        store.write_state(
            {
                "started_at": started_at,
                "updated_at": _utc_now(),
                "parser_version": PARSER_VERSION,
                "requested": len(entries),
                "extracted": extracted,
                "failed": failed,
                "skipped": skipped,
                "last_slug": entry.slug,
            }
        )

    return RunSummary(
        requested=len(entries),
        extracted=extracted,
        failed=failed,
        skipped=skipped,
    )
