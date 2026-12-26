"""Offline, fail-closed loading of acquired EUR-Lex reference documents.

A document is accepted only when its manifest entry, its provenance record and
the bytes on disk agree on identity, URL, HTTP status, accepted status, size,
SHA-256 and tool hash. Any disagreement raises a typed error. Nothing is
repaired, and the files are never written.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .errors import (
    IdentityError,
    IntegrityError,
    MissingSourceError,
    ProvenanceError,
    UnsafePathError,
)
from .models import (
    DocumentRole,
    DocumentVersion,
    ExplorerSourceVersion,
    SourceRef,
    check_celex,
    check_eurlex_url,
    is_sha256,
    validate_relative_path,
)

MANIFEST_GLOB = "acquisition_manifest_*.json"
ACQUIRED_OUTCOME = "acquired"
HASH_CHUNK_BYTES = 1 << 20


class SourceDeclaration(BaseModel):
    """What the caller states about one document. The loader verifies it, never infers it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    celex: str
    document_role: DocumentRole
    requested_url: str
    file_path: str = Field(description="File name inside the reference directory.")
    documented_version: DocumentVersion
    explorer_source_version: ExplorerSourceVersion = Field(default_factory=ExplorerSourceVersion)

    @field_validator("celex")
    @classmethod
    def _celex(cls, value: str) -> str:
        return check_celex(value)

    @field_validator("requested_url")
    @classmethod
    def _url(cls, value: str) -> str:
        return check_eurlex_url(value)

    @field_validator("file_path")
    @classmethod
    def _path(cls, value: str) -> str:
        return validate_relative_path(value)


def load_source_ref(reference_dir: Path | str, declaration: SourceDeclaration) -> SourceRef:
    """Verify one acquired document offline and return its integrity record."""
    root = Path(reference_dir)
    if not root.is_dir() or root.is_symlink():
        raise MissingSourceError(f"reference directory is missing or not a directory: {root}")

    manifest_name, manifest_sha, manifest, entry = _find_entry(root, declaration)
    _check_entry(entry, declaration)

    doc_path = _regular_file(root, declaration.file_path, MissingSourceError, "document")
    provenance_rel = _str(entry, "provenance_file")
    prov_path = _regular_file(root, provenance_rel, ProvenanceError, "provenance record")
    provenance = _read_json_object(prov_path, "provenance record")
    _check_provenance(provenance, entry, manifest)

    # Size first, then digest. A size mismatch is reported as a size mismatch.
    actual_sha, actual_size = _digest(doc_path)
    expected_size = _int(entry, "file_size_bytes")
    if actual_size != expected_size:
        raise IntegrityError(
            f"file size mismatch for {declaration.file_path!r}: "
            f"{actual_size} bytes on disk, {expected_size} recorded"
        )
    if actual_sha != entry["sha256"]:
        raise IntegrityError(f"sha256 mismatch for {declaration.file_path!r}")

    try:
        return SourceRef(
            celex=declaration.celex,
            document_role=declaration.document_role,
            requested_url=declaration.requested_url,
            final_url=_str(entry, "final_url"),
            documented_version=declaration.documented_version,
            explorer_source_version=declaration.explorer_source_version,
            source_path=declaration.file_path,
            sha256=actual_sha,
            size_bytes=actual_size,
            http_status=200,
            retrieved_at=_str(entry, "retrieved_at"),
            provenance_status="accepted",
            manifest_file=manifest_name,
            manifest_sha256=manifest_sha,
            provenance_file=provenance_rel,
            tool_sha256=manifest["tool_sha256"],
            legal_source_verification="not_performed",
        )
    except ValidationError as exc:
        raise ProvenanceError(
            f"invalid source metadata for {declaration.file_path!r}: {exc.errors()[0]['msg']}"
        ) from exc


# --- manifest ----------------------------------------------------------------

def _find_entry(
    root: Path, declaration: SourceDeclaration
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    matches: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []
    for manifest_path in sorted(root.glob(MANIFEST_GLOB)):
        manifest, manifest_sha = _read_manifest(manifest_path)
        for entry in manifest["entries"]:
            if entry.get("file_path") == declaration.file_path:
                matches.append((manifest_path.name, manifest_sha, manifest, entry))
    if not matches:
        raise ProvenanceError(f"no acquisition manifest entry for {declaration.file_path!r}")
    if len(matches) > 1:
        raise ProvenanceError(
            f"{len(matches)} conflicting manifest entries for {declaration.file_path!r}"
        )
    return matches[0]


def _read_manifest(path: Path) -> tuple[dict[str, Any], str]:
    if path.is_symlink():
        raise UnsafePathError(f"manifest is a symbolic link: {path.name!r}")
    raw = path.read_bytes()
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProvenanceError(f"manifest is not valid JSON: {path.name!r}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ProvenanceError(f"manifest has no entries list: {path.name!r}")
    if not all(isinstance(item, dict) for item in data["entries"]):
        raise ProvenanceError(f"manifest entry is not an object: {path.name!r}")
    if data.get("legal_source_verification") != "not_performed":
        raise ProvenanceError(f"manifest does not record not_performed: {path.name!r}")
    if not is_sha256(data.get("tool_sha256")):
        raise ProvenanceError(f"manifest has no valid tool_sha256: {path.name!r}")
    return data, hashlib.sha256(raw).hexdigest()


def _check_entry(entry: dict[str, Any], declaration: SourceDeclaration) -> None:
    if entry.get("outcome") != ACQUIRED_OUTCOME:
        raise ProvenanceError(f"outcome is {entry.get('outcome')!r}, not 'acquired'")
    if entry.get("transport_status") != "ok":
        raise ProvenanceError("transport_status is not 'ok'")
    http = entry.get("http_status")
    if not isinstance(http, int) or isinstance(http, bool) or http != 200:
        raise ProvenanceError(f"HTTP status is {http!r}, not 200")
    if entry.get("legal_source_verification") != "not_performed":
        raise ProvenanceError("entry does not record legal_source_verification not_performed")
    if not is_sha256(entry.get("sha256")):
        raise ProvenanceError("manifest entry has no valid sha256")
    if _str(entry, "requested_url") != declaration.requested_url:
        raise IdentityError(
            f"requested URL {entry['requested_url']!r} does not match the declared "
            f"{declaration.requested_url!r}"
        )
    final_url = _str(entry, "final_url")
    _check_url(final_url)
    if final_url != entry["requested_url"] and not entry.get("redirect_chain"):
        raise ProvenanceError("final URL differs from requested URL with no recorded redirect")
    _str(entry, "provenance_file")
    _str(entry, "retrieved_at")
    _int(entry, "file_size_bytes")


# --- provenance ----------------------------------------------------------------

def _check_provenance(
    provenance: dict[str, Any], entry: dict[str, Any], manifest: dict[str, Any]
) -> None:
    _expect(provenance, "status", "accepted")
    _expect(provenance, "legal_source_verification", "not_performed")
    _expect(provenance, "http_status", 200)
    _expect(provenance, "requested_url", entry["requested_url"])
    _expect(provenance, "final_url", entry["final_url"])
    _expect(provenance, "file_path", entry["file_path"])
    _expect(provenance, "sha256", entry["sha256"])
    _expect(provenance, "size_bytes", entry["file_size_bytes"])
    _expect(provenance, "retrieved_at", entry["retrieved_at"])
    _expect(provenance, "tool_sha256", manifest["tool_sha256"])


def _expect(record: dict[str, Any], key: str, expected: Any) -> None:
    if key not in record:
        raise ProvenanceError(f"provenance record is missing field {key!r}")
    if record[key] != expected:
        raise ProvenanceError(
            f"provenance field {key!r} is {record[key]!r}, expected {expected!r}"
        )


# --- helpers -------------------------------------------------------------------

def _regular_file(root: Path, relative: str, missing_error: type[Exception], what: str) -> Path:
    try:
        validate_relative_path(relative)
    except ValueError as exc:
        raise UnsafePathError(f"{what} path is unsafe: {relative!r}") from exc
    candidate = root / relative
    if candidate.is_symlink():
        raise UnsafePathError(f"{what} is a symbolic link: {relative!r}")
    if not candidate.is_file():
        raise missing_error(f"{what} is missing: {relative!r}")
    if not candidate.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise UnsafePathError(f"{what} resolves outside the reference directory: {relative!r}")
    return candidate


def _read_json_object(path: Path, what: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_bytes())
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProvenanceError(f"{what} is not valid JSON") from exc
    if not isinstance(data, dict):
        raise ProvenanceError(f"{what} is not a JSON object")
    return data


def _digest(path: Path) -> tuple[str, int]:
    sha = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            sha.update(chunk)
            size += len(chunk)
    return sha.hexdigest(), size


def _str(record: dict[str, Any], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value:
        raise ProvenanceError(f"missing or empty string field {key!r}")
    return value


def _int(record: dict[str, Any], key: str) -> int:
    value = record.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ProvenanceError(f"missing or invalid integer field {key!r}")
    return value


def _check_url(value: str) -> None:
    try:
        check_eurlex_url(value)
    except ValueError as exc:
        raise ProvenanceError(str(exc)) from exc
