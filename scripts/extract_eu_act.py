#!/usr/bin/env python3
"""Command-line driver for the EU AI Act full-text extraction pipeline.

Examples
--------
Extract everything, resuming any previous run::

    PYTHONPATH=src .venv/bin/python scripts/extract_eu_act.py

Smoke-test three provisions::

    PYTHONPATH=src .venv/bin/python scripts/extract_eu_act.py \
        --only article-1 --only annex-1 --only recital-180

Re-render the validation report without fetching anything::

    PYTHONPATH=src .venv/bin/python scripts/extract_eu_act.py --report-only

The run is resumable: provisions already in the dataset are skipped unless
``--no-resume`` is given. ``--force`` deletes previous run outputs and is the
only operation here that removes data, so it must be stated explicitly.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from enterprise_knowledge.ingestion.eu_ai_act.checkpoint import (
    CheckpointStore,
)
from enterprise_knowledge.ingestion.eu_ai_act.fetcher import (
    Fetcher,
    FetchPolicy,
)
from enterprise_knowledge.ingestion.eu_ai_act.pipeline import (
    DEFAULT_INVENTORY,
    DEFAULT_OUTPUT_DIR,
    load_inventory,
    run_extraction,
    select_entries,
)
from enterprise_knowledge.ingestion.eu_ai_act.validation import (
    render_report,
    validate_corpus,
)

DEFAULT_REPORT = Path("reports/eu_ai_act_extraction_report.md")

#: FetchPolicy uses slots, so its defaults must be read from an instance
#: rather than from the class, which would yield a member descriptor.
_POLICY_DEFAULTS = FetchPolicy()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="extract_eu_act",
        description="Extract the EU AI Act corpus from the Explorer "
        "inventory into a validated JSONL dataset.",
    )
    parser.add_argument(
        "--inventory",
        type=Path,
        default=DEFAULT_INVENTORY,
        help=f"Inventory manifest (default: {DEFAULT_INVENTORY}).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Dataset directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help=f"Markdown report path (default: {DEFAULT_REPORT}).",
    )
    parser.add_argument(
        "--only",
        action="append",
        metavar="SLUG",
        help="Restrict to this slug. Repeatable.",
    )
    parser.add_argument(
        "--unit-type",
        action="append",
        choices=("article", "recital", "annex"),
        help="Restrict to this unit type. Repeatable.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Process at most N entries after other filters.",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Re-fetch entries already present in the dataset.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete previous run outputs before starting.",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Validate and report on the existing dataset; fetch nothing.",
    )
    parser.add_argument(
        "--min-interval",
        type=float,
        default=_POLICY_DEFAULTS.min_interval,
        help="Minimum seconds between requests "
        f"(default: {_POLICY_DEFAULTS.min_interval}).",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=_POLICY_DEFAULTS.max_attempts,
        help="Retry budget per URL "
        f"(default: {_POLICY_DEFAULTS.max_attempts}).",
    )
    parser.add_argument(
        "--quiet", action="store_true", help="Suppress per-unit progress."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        inventory = load_inventory(args.inventory)
    except (OSError, ValueError) as exc:
        print(f"error: cannot load inventory: {exc}", file=sys.stderr)
        return 2

    store = CheckpointStore(args.output_dir)

    if args.force:
        if args.report_only:
            print(
                "error: --force and --report-only are incompatible.",
                file=sys.stderr,
            )
            return 2
        print(f"--force: removing previous outputs in {store.directory}")
        store.reset()

    if not args.report_only:
        entries = select_entries(
            inventory,
            only=args.only,
            unit_types=args.unit_type,
            limit=args.limit,
        )
        if not entries:
            print("error: no inventory entries matched.", file=sys.stderr)
            return 2

        fetcher = Fetcher(
            policy=FetchPolicy(
                min_interval=args.min_interval,
                max_attempts=args.max_attempts,
            )
        )
        progress = None if args.quiet else lambda line: print(line, flush=True)
        print(
            f"Extracting {len(entries)} of {len(inventory)} inventory "
            f"entries into {store.directory}"
        )
        summary = run_extraction(
            entries,
            store,
            fetcher,
            resume=not args.no_resume,
            progress=progress,
        )
        print(
            f"Run finished: extracted={summary.extracted} "
            f"failed={summary.failed} skipped={summary.skipped}"
        )

    provisions = store.load_provisions()
    failures = store.load_failures()
    report = validate_corpus(inventory, provisions, failures)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        render_report(report, provisions, failures), encoding="utf-8"
    )
    json_path = args.report.with_suffix(".json")
    json_path.write_text(
        json.dumps(report.as_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print()
    print(
        f"Validation: {report.extracted_total}/{report.inventory_total} "
        f"extracted, {report.failed_total} unresolved failures"
    )
    for check in report.checks:
        if check.severity != "pass":
            print(f"  {check.severity.upper()}: {check.name} — {check.detail}")
    print(f"Report:  {args.report}")
    print(f"Report:  {json_path}")
    print(
        "Corpus status: "
        + ("COMPLETE" if report.is_complete else "NOT COMPLETE")
    )

    return 0 if not report.failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
