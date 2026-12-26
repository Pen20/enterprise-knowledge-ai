"""Pydantic schemas for EU AI Act provision records.

The schema deliberately keeps authoritative source text, website editorial
content, and derived interpretation in separate fields. A consumer that wants
only the law reads ``Provision.text``; a consumer that needs to audit the
extraction reads ``Provision.blocks``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

#: Bumped whenever a parsing rule changes in a way that alters output.
PARSER_VERSION = "1.0.0"

DATASET_ID = "eu_ai_act"
DOCUMENT_ID = "EU-2024-1689"

UnitType = Literal["article", "recital", "annex"]

#: Editorial amendment badges the Explorer renders as ``p.ecl-label`` siblings.
AmendmentMarker = Literal["AMENDED", "NEW", "DELETED", "CORRIGENDUM"]

#: Why a block is not authoritative source text.
EditorialReason = Literal["deleted_placeholder", "amendment_badge"]

EnumeratorKind = Literal[
    "arabic",            # "1." / "4a."
    "parenthesized",     # "(1)"
    "letter",            # "(a)"
    "roman",             # "(iv)"
    "letter_or_roman",   # "(i)" / "(v)" / "(x)" -- genuinely ambiguous
    "section",           # "Section A."
    "annex",             # "ANNEX III"
]


class Block(BaseModel):
    """One block-level unit of page content, in document order.

    ``text`` is verbatim apart from whitespace normalisation: runs of spaces
    collapse, and ``<br>`` becomes a newline so that line boundaries inside a
    block survive. No other rewriting is performed.
    """

    model_config = ConfigDict(extra="forbid")

    index: int = Field(description="0-based position within the provision.")
    text: str = Field(description="Verbatim text, whitespace-normalised only.")
    html_tag: str = Field(description="Source element tag, e.g. 'p'.")

    # --- tier 1 vs tier 2: authoritative text vs website editorial content ---
    is_source_text: bool = Field(
        default=True,
        description="False when the block is website editorial content "
        "rather than text of the Regulation.",
    )
    editorial_reason: EditorialReason | None = Field(
        default=None,
        description="Set when is_source_text is False.",
    )

    # --- provenance of the website's amendment overlay ---
    amendment_marker: AmendmentMarker | None = Field(
        default=None,
        description="Badge attached to this block by the preceding "
        "p.ecl-label element, if any.",
    )
    style_classes: list[str] = Field(
        default_factory=list,
        description="Raw CSS classes, retained as provenance. The Explorer "
        "signals amended passages with ecl-u-bg-* highlight classes.",
    )

    # --- tier 3: derived interpretation. Never treat as source data. ---
    derived_enumerator: str | None = Field(
        default=None,
        description="DERIVED. Leading enumerator token, e.g. '1.' or '(a)'.",
    )
    derived_enumerator_kind: EnumeratorKind | None = Field(
        default=None, description="DERIVED. Classification of the enumerator."
    )
    derived_depth: int | None = Field(
        default=None,
        description="DERIVED. Nesting depth implied by the enumerator kind.",
    )
    derived_is_ambiguous: bool = Field(
        default=False,
        description="DERIVED. True when the enumerator could be read as "
        "either a letter or a Roman numeral, e.g. '(i)'.",
    )


class Provision(BaseModel):
    """A single article, recital, or annex."""

    model_config = ConfigDict(extra="forbid")

    # --- identity ---
    dataset_id: str = DATASET_ID
    document_id: str = DOCUMENT_ID
    unit_type: UnitType
    unit_id: str = Field(description="URL slug, e.g. 'article-4a'.")
    unit_number: str = Field(description="e.g. '4a', '180', '1'.")
    unit_label: str | None = Field(
        default=None,
        description="Label as the source writes it, e.g. 'ANNEX I'.",
    )

    # --- titles: raw and normalised are both retained ---
    section_title_raw: str = Field(
        description="Verbatim <h2>. May contain upstream defects."
    )
    section_title: str = Field(description="Normalised title.")
    title_normalizations: list[str] = Field(
        default_factory=list,
        description="Normalisations applied to reach section_title.",
    )
    inventory_title: str | None = Field(
        default=None, description="Title from the manifest, for cross-check."
    )

    # --- hierarchy ---
    chapter_context: str | None = Field(
        default=None, description="e.g. 'Chapter III: ... Section 2: ...'."
    )

    # --- content ---
    blocks: list[Block] = Field(description="Every block, in document order.")
    text: str = Field(
        description="Authoritative source text only: is_source_text blocks "
        "joined with newlines. Editorial blocks are excluded."
    )
    text_sha256: str = Field(description="SHA-256 of 'text', UTF-8 encoded.")
    block_count: int
    source_text_block_count: int
    editorial_block_count: int

    # --- retrieval provenance ---
    source_url: str
    http_status: int
    http_etag: str | None = None
    http_last_modified: str | None = None
    retrieved_at: str = Field(description="ISO-8601 UTC timestamp.")
    html_sha256: str = Field(description="SHA-256 of the raw response bytes.")

    # --- source version: recorded as unverified, never assumed ---
    source_version: str | None = Field(
        default=None,
        description="Null unless independently verified. The Explorer "
        "publishes no consolidation date.",
    )
    source_version_status: Literal["unverified", "verified"] = "unverified"
    source_version_evidence: dict[str, object] = Field(
        default_factory=dict,
        description="Observable evidence bearing on which consolidated "
        "version was served.",
    )
    amendment_markers_present: list[AmendmentMarker] = Field(
        default_factory=list,
        description="Distinct badges seen in this provision.",
    )

    # --- extraction status ---
    extraction_status: Literal[
        "extracted_unvalidated", "validated"
    ] = "extracted_unvalidated"
    parser_version: str = PARSER_VERSION
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal anomalies. Never suppressed.",
    )


class FailureRecord(BaseModel):
    """An explicitly recorded extraction failure.

    Failures are persisted rather than dropped, so that the union of
    successes and failures can be reconciled against the inventory.
    """

    model_config = ConfigDict(extra="forbid")

    unit_id: str
    unit_type: UnitType | None = None
    source_url: str
    error_type: str = Field(description="Exception class name.")
    error_message: str
    http_status: int | None = None
    attempts: int
    failed_at: str = Field(description="ISO-8601 UTC timestamp.")
    parser_version: str = PARSER_VERSION
