"""HTML -> Provision parsing. Pure: performs no network access.

Keeping this module network-free is what makes every parsing rule testable
offline against saved fixtures.

Rules established by inspecting the live pages (see
docs/eu_ai_act_extraction.md for the evidence):

* Legal text lives in ``article .cnt-parag-content``. The website's
  explanatory "Summary" sits outside that element and is therefore excluded
  by construction; :func:`parse_provision` asserts this rather than assuming
  it.
* Amendment badges are ``p.ecl-label`` elements carrying a bare word such as
  ``AMENDED``, ``NEW`` or ``DELETED``. They annotate the block that follows
  them. They are captured as metadata and never joined into the legal text.
* ``<br>`` is a meaningful line boundary and becomes a newline.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from typing import get_args

from bs4 import BeautifulSoup, Tag

from .enumerators import infer_enumerator
from .models import (
    PARSER_VERSION,
    AmendmentMarker,
    Block,
    Provision,
    UnitType,
)

CONTENT_SELECTOR = "article .cnt-parag-content"
_BADGE_CLASS = "ecl-label"
_CHAPTER_SELECTOR = ".field--name-sip-chapter"

_VALID_MARKERS: frozenset[str] = frozenset(get_args(AmendmentMarker))

#: Website prose that stands in for content removed by an amendment. This is
#: not text of the Regulation and must not be presented as such.
_DELETED_PLACEHOLDER = re.compile(
    r"not present after the amendment", re.IGNORECASE
)

#: Upstream defect: the Explorer's own title field for Article 1 carries a
#: stray trailing apostrophe, present in both <h2> and og:title. We retain the
#: raw title and record the normalisation rather than silently rewriting it.
_TRAILING_APOSTROPHE = re.compile(r"['’]+$")

_ROMAN = re.compile(r"^ANNEX\s+([IVXLCDM]+)\b", re.IGNORECASE)


class ParseError(ValueError):
    """Raised when a page does not satisfy the structural contract.

    Raising rather than returning a partial record is deliberate: a provision
    is either extracted in full or recorded as an explicit failure.
    """


def normalize_whitespace(value: str) -> str:
    """Collapse whitespace runs per line while preserving line breaks."""
    lines = [" ".join(line.split()) for line in value.split("\n")]
    return "\n".join(line for line in lines if line)


def _block_text(element: Tag) -> str:
    """Extract text from a block element, turning ``<br>`` into newlines."""
    parts: list[str] = []
    for descendant in element.descendants:
        if isinstance(descendant, Tag):
            if descendant.name == "br":
                parts.append("\n")
            continue
        parts.append(str(descendant))
    return normalize_whitespace("".join(parts))


def _as_marker(text: str) -> AmendmentMarker | None:
    candidate = text.strip().upper()
    if candidate in _VALID_MARKERS:
        return candidate  # type: ignore[return-value]
    return None


def _iter_block_elements(content: Tag) -> Iterable[Tag]:
    """Yield block elements in document order.

    ``find_all("p")`` recurses, which matters: in Annex I most entries are a
    ``<p>`` wrapped in a ``<div>``. Yielding only ``<p>`` descendants gives
    document order without double-counting the wrappers.
    """
    return content.find_all("p")


def _split_unit(slug: str) -> tuple[UnitType, str]:
    for prefix, unit_type in (
        ("article-", "article"),
        ("recital-", "recital"),
        ("annex-", "annex"),
    ):
        if slug.startswith(prefix):
            number = slug[len(prefix) :]
            if not number:
                raise ParseError(f"Slug has no unit number: {slug!r}")
            return unit_type, number  # type: ignore[return-value]
    raise ParseError(f"Unsupported slug: {slug!r}")


def parse_provision(
    html: bytes | str,
    *,
    slug: str,
    source_url: str,
    retrieved_at: str,
    http_status: int = 200,
    http_etag: str | None = None,
    http_last_modified: str | None = None,
    inventory_title: str | None = None,
) -> Provision:
    """Parse one provision page into a :class:`Provision`.

    Raises :class:`ParseError` if the structural contract is not met.
    """
    unit_type, unit_number = _split_unit(slug)

    raw_bytes = html if isinstance(html, bytes) else html.encode("utf-8")
    html_sha256 = hashlib.sha256(raw_bytes).hexdigest()

    soup = BeautifulSoup(raw_bytes, "lxml")

    article = soup.select_one("article")
    if article is None:
        raise ParseError(f"No <article> element: {source_url}")

    heading = article.select_one("h2")
    if heading is None:
        raise ParseError(f"No <h2> heading: {source_url}")

    content = article.select_one(".cnt-parag-content")
    if content is None:
        raise ParseError(f"No .cnt-parag-content element: {source_url}")

    warnings: list[str] = []

    # --- titles -------------------------------------------------------
    section_title_raw = normalize_whitespace(
        heading.get_text(" ", strip=True)
    )
    section_title = section_title_raw
    title_normalizations: list[str] = []
    if _TRAILING_APOSTROPHE.search(section_title):
        section_title = _TRAILING_APOSTROPHE.sub("", section_title).rstrip()
        title_normalizations.append("stripped_trailing_apostrophe")
        warnings.append(
            "Upstream title defect: trailing apostrophe in source <h2>; "
            "raw title retained in section_title_raw."
        )

    unit_label: str | None = None
    if unit_type == "annex":
        roman = _ROMAN.match(section_title)
        unit_label = roman.group(0) if roman else section_title or None

    # --- blocks -------------------------------------------------------
    blocks: list[Block] = []
    markers_present: list[AmendmentMarker] = []
    pending_marker: AmendmentMarker | None = None

    for element in _iter_block_elements(content):
        classes = list(element.get("class") or [])
        text = _block_text(element)
        if not text:
            continue

        if _BADGE_CLASS in classes:
            marker = _as_marker(text)
            if marker is not None:
                pending_marker = marker
                if marker not in markers_present:
                    markers_present.append(marker)
                continue
            warnings.append(
                f"Unrecognised {_BADGE_CLASS} badge retained as editorial "
                f"block: {text[:60]!r}"
            )
            blocks.append(
                Block(
                    index=len(blocks),
                    text=text,
                    html_tag=element.name,
                    is_source_text=False,
                    editorial_reason="amendment_badge",
                    style_classes=classes,
                )
            )
            continue

        is_source_text = True
        editorial_reason = None
        if _DELETED_PLACEHOLDER.search(text):
            is_source_text = False
            editorial_reason = "deleted_placeholder"
            warnings.append(
                f"Website deletion placeholder excluded from source text: "
                f"{text[:60]!r}"
            )

        derived = infer_enumerator(text)
        blocks.append(
            Block(
                index=len(blocks),
                text=text,
                html_tag=element.name,
                is_source_text=is_source_text,
                editorial_reason=editorial_reason,
                amendment_marker=pending_marker,
                style_classes=classes,
                derived_enumerator=derived.token,
                derived_enumerator_kind=derived.kind,
                derived_depth=derived.depth,
                derived_is_ambiguous=derived.is_ambiguous,
            )
        )
        pending_marker = None

    if pending_marker is not None:
        warnings.append(
            f"Amendment badge {pending_marker!r} had no following block."
        )

    if not blocks:
        raise ParseError(f"No content blocks extracted: {source_url}")

    source_blocks = [b for b in blocks if b.is_source_text]
    if not source_blocks:
        raise ParseError(
            f"No authoritative source text after excluding editorial "
            f"content: {source_url}"
        )

    text = "\n".join(block.text for block in source_blocks)

    # Guard the summary-exclusion boundary rather than trusting it.
    if _summary_leaked(content):
        raise ParseError(
            f"Website explanatory Summary leaked into legal content: "
            f"{source_url}"
        )

    chapter_element = article.select_one(_CHAPTER_SELECTOR)
    chapter_context = (
        normalize_whitespace(chapter_element.get_text(" ", strip=True))
        if chapter_element is not None
        else None
    )

    if inventory_title is not None:
        expected = normalize_whitespace(inventory_title)
        if expected not in (section_title_raw, section_title):
            if unit_type == "recital" and expected == unit_number:
                pass  # Recital inventory titles are bare numbers by design.
            else:
                warnings.append(
                    f"Title differs from inventory: inventory={expected!r} "
                    f"page={section_title_raw!r}"
                )

    return Provision(
        unit_type=unit_type,
        unit_id=slug,
        unit_number=unit_number,
        unit_label=unit_label,
        section_title_raw=section_title_raw,
        section_title=section_title,
        title_normalizations=title_normalizations,
        inventory_title=inventory_title,
        chapter_context=chapter_context,
        blocks=blocks,
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        block_count=len(blocks),
        source_text_block_count=len(source_blocks),
        editorial_block_count=len(blocks) - len(source_blocks),
        source_url=source_url,
        http_status=http_status,
        http_etag=http_etag,
        http_last_modified=http_last_modified,
        retrieved_at=retrieved_at,
        html_sha256=html_sha256,
        source_version=None,
        source_version_status="unverified",
        source_version_evidence={
            "http_etag": http_etag,
            "http_last_modified": http_last_modified,
            "amendment_markers_present": list(markers_present),
            "note": (
                "The AI Act Explorer publishes no consolidation date. This "
                "page serves an amended consolidated text, evidenced by "
                "amendment badges and by articles inserted after adoption "
                "(4a, 60a, 75a-75d). The version is therefore recorded as "
                "unverified pending an independent cross-reference."
            ),
        },
        amendment_markers_present=markers_present,
        extraction_status="extracted_unvalidated",
        parser_version=PARSER_VERSION,
        warnings=warnings,
    )


def _summary_leaked(content: Tag) -> bool:
    """Detect the website's explanatory Summary inside the legal content."""
    first = content.find("p")
    if first is None:
        return False
    return _block_text(first).strip().lower().startswith("summary")
