"""Tests for provision parsing, run offline against saved fixtures.

Each test corresponds to a structural fact verified against the live site;
together they are the regression guard for the extraction contract.
"""

from __future__ import annotations

import hashlib

import pytest
from bs4 import BeautifulSoup

from enterprise_knowledge.ingestion.eu_ai_act.parser import (
    ParseError,
    normalize_whitespace,
    parse_provision,
)

ALL_FIXTURES = (
    "article-1",
    "article-3",
    "article-6",
    "annex-1",
    "annex-3",
    "recital-180",
)


# --- the three unit types all parse -----------------------------------
@pytest.mark.parametrize("slug", ALL_FIXTURES)
def test_every_unit_type_parses(parse, slug):
    provision = parse(slug)
    assert provision.unit_id == slug
    assert provision.text.strip()
    assert provision.block_count == len(provision.blocks)
    assert provision.source_text_block_count >= 1


@pytest.mark.parametrize(
    ("slug", "unit_type", "unit_number"),
    [
        ("article-1", "article", "1"),
        ("article-6", "article", "6"),
        ("annex-3", "annex", "3"),
        ("recital-180", "recital", "180"),
    ],
)
def test_unit_identity(parse, slug, unit_type, unit_number):
    provision = parse(slug)
    assert provision.unit_type == unit_type
    assert provision.unit_number == unit_number


def test_annex_label_uses_source_roman_numeral(parse):
    assert parse("annex-3").unit_label == "ANNEX III"
    assert parse("annex-1").unit_label == "ANNEX I"


# --- finding 5: upstream title defect ---------------------------------
def test_article_1_trailing_apostrophe_is_recorded_not_hidden(parse):
    """The raw title is preserved and the normalisation is declared."""
    provision = parse("article-1")
    assert provision.section_title_raw == "Article 1: Subject matter'"
    assert provision.section_title == "Article 1: Subject matter"
    assert "stripped_trailing_apostrophe" in provision.title_normalizations
    assert any("trailing apostrophe" in w for w in provision.warnings)


def test_clean_titles_are_not_normalised(parse):
    provision = parse("article-6")
    assert provision.section_title == provision.section_title_raw
    assert provision.title_normalizations == []


# --- finding 6: authentic trailing comma ------------------------------
def test_recital_180_trailing_comma_is_preserved(parse):
    """The final recital ends with a comma in the official text."""
    provision = parse("recital-180")
    assert provision.text.endswith("delivered their joint opinion on 18 June 2021,")


# --- finding 3: amendment badges are metadata, not legal text ---------
def test_amendment_badges_are_never_source_text(parse):
    provision = parse("annex-1")
    assert provision.amendment_markers_present == ["DELETED", "NEW"]
    for marker in ("DELETED", "NEW", "AMENDED"):
        assert marker not in provision.text.split("\n")
        assert not any(
            block.text.strip() == marker
            for block in provision.blocks
            if block.is_source_text
        )


def test_badge_attaches_to_the_following_block(parse):
    """The AMENDED badge annotates the paragraph it precedes."""
    provision = parse("article-1")
    assert "AMENDED" in provision.amendment_markers_present
    annotated = [b for b in provision.blocks if b.amendment_marker == "AMENDED"]
    assert len(annotated) == 1
    assert annotated[0].text.startswith("(g) measures to support innovation")
    assert annotated[0].is_source_text is True


def test_deletion_placeholder_is_excluded_from_source_text(parse):
    """Website prose standing in for deleted content is not the law."""
    provision = parse("annex-1")
    placeholders = [
        b for b in provision.blocks if not b.is_source_text
    ]
    assert len(placeholders) == 1
    assert placeholders[0].editorial_reason == "deleted_placeholder"
    assert "Not present after the amendment" in placeholders[0].text
    assert "Not present after the amendment" not in provision.text
    assert provision.editorial_block_count == 1


# --- finding 1 and 4: annex content and summary exclusion -------------
def test_annex_nested_div_entries_are_all_captured(parse):
    """Annex I entries are <p> inside <div>; none may be lost."""
    provision = parse("annex-1")
    numbered = [
        b.text
        for b in provision.blocks
        if b.is_source_text and b.derived_enumerator_kind == "arabic"
    ]
    # Items 2..21 survive; item 1 is the excluded deletion placeholder.
    assert len(numbered) == 20
    assert numbered[0].startswith("2. Directive 2009/48/EC")
    assert numbered[-1].startswith("21. Regulation (EU) 2023/1230")


@pytest.mark.parametrize("slug", ALL_FIXTURES)
def test_website_summary_never_enters_legal_text(parse, load_fixture, slug):
    """The explanatory Summary is inside <article> but must stay out."""
    provision = parse(slug)
    assert not provision.text.lstrip().lower().startswith("summary")
    assert "An AI system is considered high-risk under the AI Act" not in (
        provision.text
    )


def test_summary_is_actually_present_in_the_article_fixture(load_fixture):
    """Guards the guard: if the fixture lost its Summary, the test above
    would pass vacuously."""
    soup = BeautifulSoup(load_fixture("article-6"), "lxml")
    assert "Summary" in soup.select_one("article").get_text()


# --- hierarchy and content preservation -------------------------------
def test_lettered_points_are_preserved_in_order(parse):
    """Article 1(2) runs (a) to (g); all seven must survive in order."""
    provision = parse("article-1")
    letters = [
        b.derived_enumerator
        for b in provision.blocks
        if b.derived_enumerator_kind in ("letter", "letter_or_roman")
    ]
    assert letters == ["(a)", "(b)", "(c)", "(d)", "(e)", "(f)", "(g)"]


def test_definitions_preserve_parenthesised_numbering(parse):
    provision = parse("article-3")
    numbers = [
        b.derived_enumerator
        for b in provision.blocks
        if b.derived_enumerator_kind == "parenthesized"
    ]
    assert numbers[:3] == ["(1)", "(2)", "(3)"]
    assert len(numbers) >= 60


def test_chapter_context_is_captured_for_articles(parse):
    provision = parse("article-6")
    assert provision.chapter_context == (
        "Chapter III: High-Risk AI Systems "
        "Section 1: Classification of AI Systems as High-Risk"
    )


def test_recitals_and_annexes_have_no_chapter_context(parse):
    assert parse("recital-180").chapter_context is None
    assert parse("annex-1").chapter_context is None


def test_blocks_are_indexed_contiguously(parse):
    provision = parse("article-3")
    assert [b.index for b in provision.blocks] == list(
        range(provision.block_count)
    )


# --- provenance -------------------------------------------------------
def test_provenance_is_recorded(parse):
    provision = parse("article-1")
    assert provision.http_status == 200
    assert provision.http_etag == '"fixture-etag"'
    assert provision.retrieved_at == "2026-11-10T00:00:00Z"
    assert len(provision.html_sha256) == 64


def test_text_sha256_is_consistent(parse):
    provision = parse("annex-3")
    assert provision.text_sha256 == hashlib.sha256(
        provision.text.encode("utf-8")
    ).hexdigest()


def test_source_text_excludes_editorial_blocks(parse):
    """`text` is exactly the authoritative blocks, joined."""
    provision = parse("annex-1")
    expected = "\n".join(
        b.text for b in provision.blocks if b.is_source_text
    )
    assert provision.text == expected


def test_source_version_is_reported_unverified(parse):
    """The Explorer publishes no consolidation date; we never invent one."""
    provision = parse("article-1")
    assert provision.source_version is None
    assert provision.source_version_status == "unverified"
    assert "note" in provision.source_version_evidence


def test_inventory_title_mismatch_is_warned(parse):
    provision = parse("article-6", inventory_title="Article 6: Something else")
    assert any("differs from inventory" in w for w in provision.warnings)


def test_recital_numeric_inventory_title_is_not_a_mismatch(parse):
    """Recital inventory titles are bare numbers by design."""
    provision = parse("recital-180", inventory_title="180")
    assert not any("differs from inventory" in w for w in provision.warnings)


# --- failure behaviour: loud, never partial ---------------------------
def test_missing_article_element_raises(parse):
    with pytest.raises(ParseError, match="No <article>"):
        parse_provision(
            b"<html><body><p>nothing</p></body></html>",
            slug="article-1",
            source_url="u",
            retrieved_at="t",
        )


def test_missing_content_element_raises():
    with pytest.raises(ParseError, match="cnt-parag-content"):
        parse_provision(
            b"<html><body><article><h2>Article 1</h2></article></body></html>",
            slug="article-1",
            source_url="u",
            retrieved_at="t",
        )


def test_missing_heading_raises():
    html = (
        b"<html><body><article>"
        b'<div class="cnt-parag-content"><p>text</p></div>'
        b"</article></body></html>"
    )
    with pytest.raises(ParseError, match="No <h2>"):
        parse_provision(
            html, slug="article-1", source_url="u", retrieved_at="t"
        )


def test_empty_content_raises():
    html = (
        b"<html><body><article><h2>Article 1</h2>"
        b'<div class="cnt-parag-content"><p>  </p></div>'
        b"</article></body></html>"
    )
    with pytest.raises(ParseError, match="No content blocks"):
        parse_provision(
            html, slug="article-1", source_url="u", retrieved_at="t"
        )


def test_content_that_is_entirely_editorial_raises():
    """A page offering only a deletion placeholder is not an extraction."""
    html = (
        b"<html><body><article><h2>ANNEX I</h2>"
        b'<div class="cnt-parag-content">'
        b"<p>1. Not present after the amendment.</p>"
        b"</div></article></body></html>"
    )
    with pytest.raises(ParseError, match="No authoritative source text"):
        parse_provision(
            html, slug="annex-1", source_url="u", retrieved_at="t"
        )


def test_unsupported_slug_raises():
    with pytest.raises(ParseError, match="Unsupported slug"):
        parse_provision(b"<html></html>", slug="chapter-1", source_url="u", retrieved_at="t")


def test_unconsumed_trailing_badge_is_warned():
    html = (
        b"<html><body><article><h2>Article 1</h2>"
        b'<div class="cnt-parag-content">'
        b"<p>1. Real text.</p>"
        b'<p class="ecl-label">AMENDED</p>'
        b"</div></article></body></html>"
    )
    provision = parse_provision(
        html, slug="article-1", source_url="u", retrieved_at="t"
    )
    assert any("had no following block" in w for w in provision.warnings)


def test_unrecognised_badge_is_kept_as_editorial_with_warning():
    html = (
        b"<html><body><article><h2>Article 1</h2>"
        b'<div class="cnt-parag-content">'
        b'<p class="ecl-label">SOMETHING NEWISH</p>'
        b"<p>1. Real text.</p>"
        b"</div></article></body></html>"
    )
    provision = parse_provision(
        html, slug="article-1", source_url="u", retrieved_at="t"
    )
    assert any("Unrecognised" in w for w in provision.warnings)
    editorial = [b for b in provision.blocks if not b.is_source_text]
    assert editorial[0].editorial_reason == "amendment_badge"
    assert "SOMETHING NEWISH" not in provision.text


# --- whitespace handling ----------------------------------------------
def test_br_becomes_a_line_break():
    html = (
        b"<html><body><article><h2>ANNEX I</h2>"
        b'<div class="cnt-parag-content">'
        b"<p>first line<br/>second line</p>"
        b"</div></article></body></html>"
    )
    provision = parse_provision(
        html, slug="annex-1", source_url="u", retrieved_at="t"
    )
    assert provision.blocks[0].text == "first line\nsecond line"


def test_normalize_whitespace_collapses_runs_and_drops_blank_lines():
    assert normalize_whitespace("  a   b \n\n  c  ") == "a b\nc"
