"""Test configuration.

``src`` is put on ``sys.path`` here rather than installing the project,
because packaging (a pyproject.toml) is a project-foundation decision that
belongs to the project owner and is outside the scope of this mission.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "eu_ai_act"


@pytest.fixture(scope="session")
def fixture_dir() -> Path:
    return FIXTURE_DIR


@pytest.fixture(scope="session")
def load_fixture():
    """Return a loader for a saved provision page fixture."""

    def _load(slug: str) -> bytes:
        path = FIXTURE_DIR / f"{slug}.html"
        if not path.exists():
            raise FileNotFoundError(f"Missing fixture: {path}")
        return path.read_bytes()

    return _load


@pytest.fixture(scope="session")
def parse(load_fixture):
    """Parse a fixture with deterministic retrieval metadata."""
    from enterprise_knowledge.ingestion.eu_ai_act.parser import (
        parse_provision,
    )

    def _parse(slug: str, **overrides):
        kwargs = {
            "slug": slug,
            "source_url": (
                "https://ai-act-service-desk.ec.europa.eu/en/ai-act/" + slug
            ),
            "retrieved_at": "2026-11-10T00:00:00Z",
            "http_status": 200,
            "http_etag": '"fixture-etag"',
            "http_last_modified": "Tue, 10 Nov 2026 00:00:00 GMT",
        }
        kwargs.update(overrides)
        return parse_provision(load_fixture(slug), **kwargs)

    return _parse
