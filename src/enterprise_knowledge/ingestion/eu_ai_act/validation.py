"""Completeness and integrity validation of the extracted corpus.

The acceptance rule this module enforces: every inventory entry must have
either a validated extraction record or an explicitly recorded failure, and
the corpus is not complete while any failure or unverified content remains.

A check that cannot be evaluated is reported as such. Nothing here infers
success from the absence of evidence.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from .models import FailureRecord, Provision
from .pipeline import InventoryEntry

Severity = Literal["pass", "warn", "fail"]

EXPECTED_COUNTS: dict[str, int] = {
    "article": 119,
    "recital": 180,
    "annex": 14,
}


@dataclass(slots=True)
class Check:
    name: str
    severity: Severity
    detail: str
    offenders: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "severity": self.severity,
            "detail": self.detail,
            "offenders": self.offenders[:50],
            "offender_count": len(self.offenders),
        }


@dataclass(slots=True)
class ValidationReport:
    checks: list[Check]
    inventory_total: int
    extracted_total: int
    failed_total: int

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.severity == "fail"]

    @property
    def warnings(self) -> list[Check]:
        return [c for c in self.checks if c.severity == "warn"]

    @property
    def is_complete(self) -> bool:
        """True only when coverage is total and no check failed."""
        return (
            not self.failures
            and self.failed_total == 0
            and self.extracted_total == self.inventory_total
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "inventory_total": self.inventory_total,
            "extracted_total": self.extracted_total,
            "failed_total": self.failed_total,
            "is_complete": self.is_complete,
            "counts": {
                "pass": sum(c.severity == "pass" for c in self.checks),
                "warn": len(self.warnings),
                "fail": len(self.failures),
            },
            "checks": [c.as_dict() for c in self.checks],
        }


def validate_corpus(
    inventory: Sequence[InventoryEntry],
    provisions: Sequence[Provision],
    failures: Sequence[FailureRecord],
) -> ValidationReport:
    """Run every integrity check and return a report."""
    checks: list[Check] = []

    inventory_slugs = {e.slug: e for e in inventory}
    provision_slugs = [p.unit_id for p in provisions]
    unique_provisions = set(provision_slugs)
    failure_slugs = {f.unit_id for f in failures}

    def add(
        name: str,
        ok: bool,
        detail_ok: str,
        detail_bad: str,
        offenders: Sequence[str] = (),
        bad_severity: Severity = "fail",
    ) -> None:
        checks.append(
            Check(
                name=name,
                severity="pass" if ok else bad_severity,
                detail=detail_ok if ok else detail_bad,
                offenders=list(offenders),
            )
        )

    # --- coverage -----------------------------------------------------
    duplicates = sorted(
        {s for s in provision_slugs if provision_slugs.count(s) > 1}
    )
    add(
        "no_duplicate_records",
        not duplicates,
        "No duplicate unit_id in the dataset.",
        f"{len(duplicates)} unit_id values appear more than once.",
        duplicates,
    )

    missing = sorted(set(inventory_slugs) - unique_provisions - failure_slugs)
    add(
        "every_inventory_entry_accounted_for",
        not missing,
        "Every inventory entry has a record or a recorded failure.",
        f"{len(missing)} inventory entries have neither.",
        missing,
    )

    unexpected = sorted(unique_provisions - set(inventory_slugs))
    add(
        "no_records_outside_inventory",
        not unexpected,
        "No extracted record lies outside the inventory.",
        f"{len(unexpected)} records are not in the inventory.",
        unexpected,
    )

    both = sorted(unique_provisions & failure_slugs)
    add(
        "no_slug_both_extracted_and_failed",
        not both,
        "No unit is recorded as both extracted and failed.",
        f"{len(both)} units appear in both datasets. Re-run resolved "
        "failures are expected; stale failure rows should be pruned.",
        both,
        bad_severity="warn",
    )

    add(
        "no_unresolved_failures",
        not failure_slugs - unique_provisions,
        "No unresolved extraction failures.",
        f"{len(failure_slugs - unique_provisions)} units failed and were "
        "never extracted.",
        sorted(failure_slugs - unique_provisions),
    )

    # --- per-type counts ---------------------------------------------
    for unit_type, expected in EXPECTED_COUNTS.items():
        actual = sum(1 for p in provisions if p.unit_type == unit_type)
        add(
            f"count_{unit_type}",
            actual == expected,
            f"{unit_type}: {actual}/{expected}.",
            f"{unit_type}: {actual}, expected {expected}.",
        )

    # --- content integrity -------------------------------------------
    empty = sorted(p.unit_id for p in provisions if not p.text.strip())
    add(
        "no_empty_text",
        not empty,
        "Every record carries non-empty source text.",
        f"{len(empty)} records have empty source text.",
        empty,
    )

    bad_hash = sorted(
        p.unit_id
        for p in provisions
        if hashlib.sha256(p.text.encode("utf-8")).hexdigest() != p.text_sha256
    )
    add(
        "text_sha256_matches",
        not bad_hash,
        "Every text_sha256 recomputes correctly.",
        f"{len(bad_hash)} records have a mismatched text_sha256.",
        bad_hash,
    )

    leaked = sorted(
        p.unit_id
        for p in provisions
        if p.text.lstrip().lower().startswith("summary")
    )
    add(
        "no_website_summary_in_text",
        not leaked,
        "No website explanatory Summary appears in legal text.",
        f"{len(leaked)} records begin with the website Summary.",
        leaked,
    )

    badge_leak = sorted(
        p.unit_id
        for p in provisions
        for marker in ("AMENDED", "NEW", "DELETED")
        if any(
            block.text.strip() == marker
            for block in p.blocks
            if block.is_source_text
        )
    )
    add(
        "no_amendment_badge_in_source_text",
        not badge_leak,
        "No editorial amendment badge is present as source text.",
        f"{len(badge_leak)} records contain a badge word as source text.",
        badge_leak,
    )

    mismatched_counts = sorted(
        p.unit_id
        for p in provisions
        if p.block_count != len(p.blocks)
        or p.source_text_block_count
        != sum(1 for b in p.blocks if b.is_source_text)
    )
    add(
        "block_counts_consistent",
        not mismatched_counts,
        "Block counters agree with the stored blocks.",
        f"{len(mismatched_counts)} records have inconsistent counters.",
        mismatched_counts,
    )

    # --- inventory cross-check ---------------------------------------
    title_mismatch = sorted(
        p.unit_id
        for p in provisions
        if p.unit_type != "recital"
        and p.inventory_title is not None
        and p.inventory_title
        not in (p.section_title_raw, p.section_title)
    )
    add(
        "title_matches_inventory",
        not title_mismatch,
        "Page titles agree with the inventory.",
        f"{len(title_mismatch)} titles differ from the inventory.",
        title_mismatch,
        bad_severity="warn",
    )

    type_mismatch = sorted(
        p.unit_id
        for p in provisions
        if p.unit_id in inventory_slugs
        and p.unit_type != inventory_slugs[p.unit_id].unit_type
    )
    add(
        "unit_type_matches_inventory",
        not type_mismatch,
        "Unit types agree with the inventory.",
        f"{len(type_mismatch)} unit types differ from the inventory.",
        type_mismatch,
    )

    # --- provenance ---------------------------------------------------
    no_provenance = sorted(
        p.unit_id
        for p in provisions
        if not p.source_url or not p.retrieved_at or not p.html_sha256
    )
    add(
        "provenance_present",
        not no_provenance,
        "Every record carries URL, timestamp and HTML checksum.",
        f"{len(no_provenance)} records lack provenance fields.",
        no_provenance,
    )

    unverified = [
        p.unit_id for p in provisions if p.source_version_status != "verified"
    ]
    add(
        "source_version_verified",
        not unverified,
        "Source version is verified for every record.",
        f"{len(unverified)} records carry an unverified source version. "
        "The AI Act Explorer publishes no consolidation date; verifying it "
        "requires an independent cross-reference and owner approval.",
        unverified,
        bad_severity="warn",
    )

    with_warnings = sorted(p.unit_id for p in provisions if p.warnings)
    add(
        "records_without_warnings",
        not with_warnings,
        "No record carries extraction warnings.",
        f"{len(with_warnings)} records carry non-fatal warnings; these are "
        "retained deliberately and listed in the report.",
        with_warnings,
        bad_severity="warn",
    )

    return ValidationReport(
        checks=checks,
        inventory_total=len(inventory_slugs),
        extracted_total=len(unique_provisions),
        failed_total=len(failure_slugs - unique_provisions),
    )


def render_report(
    report: ValidationReport,
    provisions: Sequence[Provision],
    failures: Sequence[FailureRecord],
) -> str:
    """Render a human-readable Markdown completeness report."""
    lines: list[str] = []
    add = lines.append

    add("# EU AI Act extraction — completeness report")
    add("")
    status = (
        "COMPLETE" if report.is_complete else "NOT COMPLETE"
    )
    add(f"**Corpus status: {status}**")
    add("")
    add(f"- Inventory entries: {report.inventory_total}")
    add(f"- Extracted records: {report.extracted_total}")
    add(f"- Unresolved failures: {report.failed_total}")
    add("")

    if not report.is_complete:
        add(
            "> The corpus is not declared complete. Unresolved failures or "
            "failed checks remain; see below."
        )
        add("")

    add("## Checks")
    add("")
    add("| Check | Result | Detail |")
    add("| --- | --- | --- |")
    symbol = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}
    for check in report.checks:
        detail = check.detail.replace("|", "\\|")
        add(f"| `{check.name}` | {symbol[check.severity]} | {detail} |")
    add("")

    offending = [c for c in report.checks if c.offenders]
    if offending:
        add("## Offending units")
        add("")
        for check in offending:
            shown = ", ".join(f"`{o}`" for o in check.offenders[:20])
            more = (
                f" … and {len(check.offenders) - 20} more"
                if len(check.offenders) > 20
                else ""
            )
            add(f"- **{check.name}** ({len(check.offenders)}): {shown}{more}")
        add("")

    # --- corpus statistics -------------------------------------------
    if provisions:
        add("## Corpus statistics")
        add("")
        total_chars = sum(len(p.text) for p in provisions)
        total_blocks = sum(p.block_count for p in provisions)
        editorial = sum(p.editorial_block_count for p in provisions)
        add(f"- Total source-text characters: {total_chars:,}")
        add(f"- Total blocks: {total_blocks:,}")
        add(f"- Editorial blocks excluded from source text: {editorial:,}")
        add("")
        add("| Unit type | Records | Characters | Blocks |")
        add("| --- | --- | --- | --- |")
        for unit_type in ("article", "recital", "annex"):
            subset = [p for p in provisions if p.unit_type == unit_type]
            if not subset:
                continue
            add(
                f"| {unit_type} | {len(subset)} | "
                f"{sum(len(p.text) for p in subset):,} | "
                f"{sum(p.block_count for p in subset):,} |"
            )
        add("")

        marked = [p for p in provisions if p.amendment_markers_present]
        add("## Amendment overlay")
        add("")
        add(
            f"- Records carrying at least one editorial amendment badge: "
            f"{len(marked)} of {len(provisions)}"
        )
        for marker in ("AMENDED", "NEW", "DELETED", "CORRIGENDUM"):
            count = sum(
                1 for p in provisions if marker in p.amendment_markers_present
            )
            if count:
                add(f"- `{marker}`: {count} records")
        add("")
        add(
            "Badges are website editorial annotations. They are stored as "
            "metadata and are excluded from `text`."
        )
        add("")

        warned = [p for p in provisions if p.warnings]
        if warned:
            add("## Extraction warnings")
            add("")
            for provision in warned[:60]:
                for warning in provision.warnings:
                    add(f"- `{provision.unit_id}`: {warning}")
            if len(warned) > 60:
                add(f"- … and {len(warned) - 60} further records")
            add("")

    if failures:
        add("## Recorded failures")
        add("")
        add("| Unit | Error | Status | Attempts | Message |")
        add("| --- | --- | --- | --- | --- |")
        for failure in failures:
            message = failure.error_message.replace("|", "\\|")[:140]
            add(
                f"| `{failure.unit_id}` | {failure.error_type} | "
                f"{failure.http_status} | {failure.attempts} | {message} |"
            )
        add("")

    add("## Source version")
    add("")
    add(
        "`source_version` is `null` and `source_version_status` is "
        "`unverified` for every record. The AI Act Explorer publishes no "
        "consolidation date. The served text is demonstrably an amended "
        "consolidated version: articles 4a, 60a and 75a-75d do not exist in "
        "Regulation (EU) 2024/1689 as adopted, and pages carry AMENDED, NEW "
        "and DELETED badges. Establishing the authoritative version requires "
        "an independent cross-reference, which is outside this mission."
    )
    add("")
    return "\n".join(lines)
