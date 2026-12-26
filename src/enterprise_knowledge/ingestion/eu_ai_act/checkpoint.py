"""Resumable, crash-safe persistence for the extraction run.

Two guarantees matter here. First, a killed run must be resumable without
re-fetching what already succeeded. Second, a crash must not leave a
half-written record behind, because a truncated JSON line would silently
corrupt the dataset.

Records are therefore appended one line at a time with an explicit flush and
fsync, and the checkpoint index is replaced atomically via os.replace.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .models import FailureRecord, Provision

PROVISIONS_FILENAME = "provisions.jsonl"
FAILURES_FILENAME = "failures.jsonl"
STATE_FILENAME = "state.json"


def _append_jsonl(path: Path, payload: dict[str, object]) -> None:
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    """Read a JSONL file, tolerating a truncated final line.

    A truncated last line can only come from a crash mid-write; it is dropped
    with the record treated as never written, which is consistent with the
    checkpoint index.
    """
    if not path.exists():
        return []
    records: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


@dataclass(slots=True)
class CheckpointStore:
    """Append-only dataset plus an atomically-replaced completion index."""

    directory: Path

    def __post_init__(self) -> None:
        self.directory = Path(self.directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    @property
    def provisions_path(self) -> Path:
        return self.directory / PROVISIONS_FILENAME

    @property
    def failures_path(self) -> Path:
        return self.directory / FAILURES_FILENAME

    @property
    def state_path(self) -> Path:
        return self.directory / STATE_FILENAME

    # --- reads --------------------------------------------------------
    def completed_slugs(self) -> set[str]:
        return {
            str(record["unit_id"])
            for record in _read_jsonl(self.provisions_path)
            if "unit_id" in record
        }

    def failed_slugs(self) -> set[str]:
        return {
            str(record["unit_id"])
            for record in _read_jsonl(self.failures_path)
            if "unit_id" in record
        }

    def load_provisions(self) -> list[Provision]:
        return [
            Provision.model_validate(record)
            for record in _read_jsonl(self.provisions_path)
        ]

    def load_failures(self) -> list[FailureRecord]:
        return [
            FailureRecord.model_validate(record)
            for record in _read_jsonl(self.failures_path)
        ]

    # --- writes -------------------------------------------------------
    def append_provision(self, provision: Provision) -> None:
        _append_jsonl(self.provisions_path, provision.model_dump(mode="json"))

    def append_failure(self, failure: FailureRecord) -> None:
        _append_jsonl(self.failures_path, failure.model_dump(mode="json"))

    def write_state(self, state: dict[str, object]) -> None:
        """Replace the checkpoint index atomically."""
        temporary = self.state_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        os.replace(temporary, self.state_path)

    def read_state(self) -> dict[str, object]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def reset(self) -> None:
        """Remove run outputs. Only invoked behind an explicit --force."""
        for path in (
            self.provisions_path,
            self.failures_path,
            self.state_path,
        ):
            path.unlink(missing_ok=True)
