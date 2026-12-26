"""Tests for derived enumerator inference."""

from __future__ import annotations

import pytest

from enterprise_knowledge.ingestion.eu_ai_act.enumerators import (
    infer_enumerator,
)


@pytest.mark.parametrize(
    ("text", "token", "kind", "depth"),
    [
        ("1. The purpose of this Regulation", "1.", "arabic", 1),
        ("2. This Regulation lays down:", "2.", "arabic", 1),
        ("4a. An inserted article paragraph", "4a.", "arabic", 1),
        ("(1) 'AI system' means", "(1)", "parenthesized", 1),
        ("(a) harmonised rules for placing", "(a)", "letter", 2),
        ("(h) a later point", "(h)", "letter", 2),
        ("(aa) a two-letter point", "(aa)", "letter", 2),
        ("(iv) a Roman point", "(iv)", "roman", 3),
        ("(viii) another Roman point", "(viii)", "roman", 3),
        ("Section A. List of Union legislation", "Section A.", "section", 0),
        ("ANNEX III High-risk AI systems", "ANNEX III", "annex", 0),
    ],
)
def test_recognised_enumerators(text, token, kind, depth):
    result = infer_enumerator(text)
    assert result.token == token
    assert result.kind == kind
    assert result.depth == depth
    assert result.is_ambiguous is False


@pytest.mark.parametrize(
    "text",
    [
        "(i) a point",
        "(v) a point",
        "(x) a point",
        "(ii) a point",
        "(xx) a point",
    ],
)
def test_letter_roman_overlap_is_reported_ambiguous(text):
    """Tokens readable as both a letter point and a small Roman numeral."""
    result = infer_enumerator(text)
    assert result.kind == "letter_or_roman"
    assert result.is_ambiguous is True


@pytest.mark.parametrize("text", ["(c)", "(d)", "(l)", "(m)", "(cc)"])
def test_large_roman_values_are_read_as_letters(text):
    """(c) is Roman 100, but no enumerated list reaches position 100."""
    result = infer_enumerator(text + " a point")
    assert result.kind == "letter"
    assert result.is_ambiguous is False


@pytest.mark.parametrize(
    "text",
    [
        "An unnumbered continuation of the previous point.",
        "High-risk AI systems referred to in Article 6(2)",
        "",
        "   ",
    ],
)
def test_unnumbered_text_yields_no_enumerator(text):
    """Absence of enumeration is reported as null, never guessed."""
    result = infer_enumerator(text)
    assert result.token is None
    assert result.kind is None
    assert result.depth is None


def test_enumerator_requires_a_delimiter():
    """'1.5 million' must not be read as paragraph 1."""
    assert infer_enumerator("1.5 million euro").kind is None


def test_module_doctests_pass():
    """The docstring examples are part of the contract."""
    import doctest

    from enterprise_knowledge.ingestion.eu_ai_act import enumerators

    result = doctest.testmod(enumerators, verbose=False)
    assert result.failed == 0, f"{result.failed} doctest(s) failed"
    assert result.attempted > 0, "no doctests were collected"
