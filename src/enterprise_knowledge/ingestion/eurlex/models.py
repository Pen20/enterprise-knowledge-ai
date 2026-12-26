"""Pydantic models for the EUR-Lex reference parser foundation.

Rules that shape every model here:
  1. Raw extracted text and normalized text are separate fields. Normalized
     text is never called verbatim, and every change is listed in
     ``normalization_steps``.
  2. Derived values carry a ``derived_`` prefix and are not source data.
  3. Legal source verification is ``not_performed``. No model can express a
     verified legal source.
  4. Documented reference versions and the unverified Explorer source
     version are separate objects and are never merged.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ALLOWED_HOST = "eur-lex.europa.eu"

_CELEX = re.compile(r"\d{5}[A-Z]\d{4}(?:-\d{8})?")  # consolidated form adds -YYYYMMDD
_SHA256 = re.compile(r"[0-9a-f]{64}")

DocumentRole = Literal["original_act", "amending_act", "consolidated_reference"]
UnitType = Literal["recital", "article", "annex"]
ContentRole = Literal["normative", "explanatory", "heading", "editorial", "unclassified"]
AmbiguityFlag = Literal[
    "enumerator_ambiguous",
    "hierarchy_uncertain",
    "role_uncertain",
    "text_uncertain",
    "structure_ambiguous",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- shared checks ----------------------------------------------------------

def is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def check_celex(value: str) -> str:
    if not _CELEX.fullmatch(value):
        raise ValueError(f"invalid CELEX identifier: {value!r}")
    return value


def check_eurlex_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.hostname != ALLOWED_HOST or parts.username or parts.password:
        raise ValueError(f"not an https EUR-Lex URL: {value!r}")
    return value


def validate_relative_path(value: str) -> str:
    """Accept only plain relative POSIX paths with no traversal or drive syntax."""
    if (
        not value
        or value != value.strip()
        or any(bad in value for bad in ("\\", ":", "\x00", "//"))
        or value.endswith("/")
    ):
        raise ValueError(f"unsafe path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"unsafe path: {value!r}")
    return value


def qualified_identifier(celex: str, unit_type: str, unit_number: str) -> str:
    """Source-qualified identifier, e.g. ``32024R1689:recital:12``."""
    return f"{celex}:{unit_type}:{unit_number}"


def canonical_json(model: BaseModel) -> str:
    """Byte-stable JSON: sorted keys, compact separators, UTF-8 text."""
    return json.dumps(
        model.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )


def _punctuation(text: str) -> str:
    return "".join(ch for ch in text if unicodedata.category(ch).startswith("P"))


# --- source identity ----------------------------------------------------------

class DocumentVersion(_Strict):
    """Version documented for a reference document, with its evidence."""

    label: str | None = None
    evidence: str | None = Field(default=None, description="Where the label was documented.")
    status: Literal["documented", "not_established"]

    @model_validator(mode="after")
    def _check(self) -> DocumentVersion:
        if self.status == "documented":
            if not self.label or not self.evidence:
                raise ValueError("a documented version requires a label and evidence")
        elif self.label is not None or self.evidence is not None:
            raise ValueError("a not_established version cannot carry a label or evidence")
        return self


class ExplorerSourceVersion(_Strict):
    """Version shown by the AI Act Explorer. Always unverified here."""

    label: str | None = None
    status: Literal["unverified"] = "unverified"


class SourceRef(_Strict):
    """Integrity and provenance record for one acquired reference document."""

    celex: str
    document_role: DocumentRole
    requested_url: str
    final_url: str
    documented_version: DocumentVersion
    explorer_source_version: ExplorerSourceVersion = Field(default_factory=ExplorerSourceVersion)
    source_path: str = Field(description="Path relative to the reference directory.")
    sha256: str
    size_bytes: int = Field(ge=0)
    http_status: int
    retrieved_at: str = Field(description="ISO-8601 timestamp with timezone.")
    provenance_status: Literal["accepted"]
    manifest_file: str
    manifest_sha256: str
    provenance_file: str
    tool_sha256: str
    legal_source_verification: Literal["not_performed"] = "not_performed"

    @field_validator("celex")
    @classmethod
    def _celex(cls, value: str) -> str:
        return check_celex(value)

    @field_validator("requested_url", "final_url")
    @classmethod
    def _urls(cls, value: str) -> str:
        return check_eurlex_url(value)

    @field_validator("source_path", "manifest_file", "provenance_file")
    @classmethod
    def _paths(cls, value: str) -> str:
        return validate_relative_path(value)

    @field_validator("sha256", "manifest_sha256", "tool_sha256")
    @classmethod
    def _digests(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError(f"not a SHA-256 hex digest: {value!r}")
        return value

    @field_validator("http_status")
    @classmethod
    def _http(cls, value: int) -> int:
        if value != 200:
            raise ValueError("only HTTP 200 sources are accepted")
        return value

    @field_validator("retrieved_at")
    @classmethod
    def _timestamp(cls, value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"invalid timestamp: {value!r}") from exc
        if parsed.tzinfo is None:
            raise ValueError("retrieved_at must include a timezone")
        return value


class SourceAnchor(_Strict):
    """Location of content inside one source document."""

    celex: str
    source_sha256: str
    locator: str = Field(min_length=1, description="Element or node path in the source.")
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)

    @field_validator("celex")
    @classmethod
    def _celex(cls, value: str) -> str:
        return check_celex(value)

    @field_validator("source_sha256")
    @classmethod
    def _digest(cls, value: str) -> str:
        if not is_sha256(value):
            raise ValueError(f"not a SHA-256 hex digest: {value!r}")
        return value

    @model_validator(mode="after")
    def _check_span(self) -> SourceAnchor:
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end must be set together")
        if self.char_start is not None and self.char_end < self.char_start:
            raise ValueError("char_end precedes char_start")
        return self


# --- content ---------------------------------------------------------------

class ContentBlock(_Strict):
    """One ordered block of source content."""

    index: int = Field(ge=0, description="Position in document order.")
    parent_index: int | None = Field(default=None, ge=0)
    raw_text: str = Field(description="Text as extracted, punctuation unchanged.")
    normalized_text: str = Field(description="Derived. Never verbatim.")
    normalization_steps: list[str] = Field(default_factory=list)
    original_punctuation: str = Field(description="Punctuation characters of raw_text, in order.")
    derived_hierarchy: str | None = Field(default=None, description="DERIVED.")
    derived_enumerator: str | None = Field(default=None, description="DERIVED.")
    source_anchor: SourceAnchor
    content_role: ContentRole = Field(description="Required. Content is not assumed normative.")
    ambiguity_flags: list[AmbiguityFlag] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_block(self) -> ContentBlock:
        if self.parent_index is not None and self.parent_index >= self.index:
            raise ValueError("parent_index must refer to an earlier block")
        if self.normalized_text != self.raw_text and not self.normalization_steps:
            raise ValueError("normalized_text differs from raw_text without normalization_steps")
        if self.original_punctuation != _punctuation(self.raw_text):
            raise ValueError("original_punctuation does not match raw_text")
        return self


class LegalProvision(_Strict):
    """One recital, article or annex, identified within its source act."""

    qualified_id: str = Field(description="'<CELEX>:<unit_type>:<unit_number>'.")
    source_celex: str
    document_role: DocumentRole
    unit_type: UnitType
    unit_number: str = Field(min_length=1)
    title: str | None = None
    source_anchor: SourceAnchor
    blocks: list[ContentBlock] = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)
    ambiguity_flags: list[AmbiguityFlag] = Field(default_factory=list)

    @field_validator("source_celex")
    @classmethod
    def _celex(cls, value: str) -> str:
        return check_celex(value)

    @model_validator(mode="after")
    def _check_provision(self) -> LegalProvision:
        expected = qualified_identifier(self.source_celex, self.unit_type, self.unit_number)
        if self.qualified_id != expected:
            raise ValueError(f"qualified_id must be {expected!r}")
        if self.source_anchor.celex != self.source_celex:
            raise ValueError("source_anchor CELEX does not match source_celex")
        for position, block in enumerate(self.blocks):
            if block.index != position:
                raise ValueError("block indices must run contiguously from 0")
            if block.source_anchor.celex != self.source_celex:
                raise ValueError(f"block {position} anchor CELEX does not match source_celex")
        return self


# --- tables ------------------------------------------------------------------

class TableCell(_Strict):
    row_index: int = Field(ge=0)
    col_index: int = Field(ge=0)
    rowspan: int = Field(default=1, ge=1)
    colspan: int = Field(default=1, ge=1)
    is_header: bool = False
    raw_text: str
    normalized_text: str = Field(description="Derived. Never verbatim.")
    source_anchor: SourceAnchor
    ambiguity_flags: list[AmbiguityFlag] = Field(default_factory=list)


class TableRow(_Strict):
    index: int = Field(ge=0)
    cells: list[TableCell] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_row(self) -> TableRow:
        if any(cell.row_index != self.index for cell in self.cells):
            raise ValueError("cell row_index does not match its row")
        columns = [cell.col_index for cell in self.cells]
        if columns != sorted(set(columns)):
            raise ValueError("cells must be in strictly increasing column order")
        return self


class Table(_Strict):
    table_index: int = Field(ge=0)
    header_row_count: int = Field(default=0, ge=0, description="Leading rows that are headers.")
    rows: list[TableRow] = Field(min_length=1)
    source_anchor: SourceAnchor
    ambiguity_flags: list[AmbiguityFlag] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_table(self) -> Table:
        if [row.index for row in self.rows] != list(range(len(self.rows))):
            raise ValueError("row indices must run contiguously from 0")
        if self.header_row_count > len(self.rows):
            raise ValueError("header_row_count exceeds the number of rows")
        occupied: set[tuple[int, int]] = set()
        for row in self.rows:
            for cell in row.cells:
                if cell.row_index + cell.rowspan > len(self.rows):
                    raise ValueError(f"rowspan of cell at row {cell.row_index} exceeds the table")
                if row.index < self.header_row_count and not cell.is_header:
                    raise ValueError("cells in header rows must be marked is_header")
                for dr in range(cell.rowspan):
                    for dc in range(cell.colspan):
                        slot = (cell.row_index + dr, cell.col_index + dc)
                        if slot in occupied:
                            raise ValueError(f"cell overlaps another cell at {slot}")
                        occupied.add(slot)
        return self
