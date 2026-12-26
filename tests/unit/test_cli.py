"""Tests for the command-line driver.

These guard the argument surface, including the slots-dataclass default
pitfall that a live smoke test exposed: reading ``FetchPolicy.max_attempts``
off the class yields a member descriptor, not the default value.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = REPO_ROOT / "scripts" / "extract_eu_act.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("extract_eu_act", CLI_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["extract_eu_act"] = module
    spec.loader.exec_module(module)
    return module


def test_policy_defaults_are_real_numbers(cli):
    """Regression: slots-dataclass class access returns a descriptor."""
    args = cli.build_parser().parse_args([])
    assert isinstance(args.min_interval, float)
    assert isinstance(args.max_attempts, int)
    assert args.max_attempts >= 1
    assert args.min_interval > 0


def test_defaults_point_at_project_paths(cli):
    args = cli.build_parser().parse_args([])
    assert args.inventory == Path("data/manifests/eu_act_links.json")
    assert args.output_dir == Path("data/processed/eu_ai_act")
    assert args.report.suffix == ".md"
    assert args.force is False
    assert args.no_resume is False


def test_repeatable_filters_accumulate(cli):
    args = cli.build_parser().parse_args(
        ["--only", "article-1", "--only", "annex-3", "--unit-type", "annex"]
    )
    assert args.only == ["article-1", "annex-3"]
    assert args.unit_type == ["annex"]


def test_force_with_report_only_is_rejected(cli, tmp_path, capsys):
    code = cli.main(
        ["--force", "--report-only", "--output-dir", str(tmp_path)]
    )
    assert code == 2
    assert "incompatible" in capsys.readouterr().err


def test_missing_inventory_exits_cleanly(cli, tmp_path, capsys):
    code = cli.main(["--inventory", str(tmp_path / "nope.json")])
    assert code == 2
    assert "cannot load inventory" in capsys.readouterr().err


def test_no_matching_entries_exits_cleanly(cli, tmp_path, capsys):
    code = cli.main(
        ["--only", "article-99999", "--output-dir", str(tmp_path)]
    )
    assert code == 2
    assert "no inventory entries matched" in capsys.readouterr().err


def test_report_only_on_empty_dataset_reports_incomplete(
    cli, tmp_path, capsys
):
    """Report-only must never fetch, and must not claim completeness."""
    report = tmp_path / "r.md"
    code = cli.main(
        ["--report-only", "--output-dir", str(tmp_path), "--report", str(report)]
    )
    out = capsys.readouterr().out
    assert code == 1
    assert "NOT COMPLETE" in out
    assert report.exists()
    assert report.with_suffix(".json").exists()
