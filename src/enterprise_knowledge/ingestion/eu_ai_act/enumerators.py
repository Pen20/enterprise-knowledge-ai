"""Derived hierarchy inference for EU AI Act provision text.

The AI Act Explorer renders every block as a ``<p>`` or ``<div>``; it uses no
``<ol>``, ``<ul>``, ``<li>`` or ``<table>`` elements. The enumeration of
paragraphs and points therefore exists only in the text itself.

Everything this module produces is consequently an *interpretation* of that
text, not structure read from the source. Callers must keep it in the
``derived_*`` fields and must not treat it as authoritative. Where a token is
genuinely ambiguous the ambiguity is reported rather than guessed away.

Parenthesised lowercase tokens are the hard case. EU drafting uses both
letter points ``(a)...(z)``, continuing ``(aa), (bb), (cc)...``, and Roman
points ``(i), (ii), (iii)...``. The conventions overlap only for tokens that
are simultaneously a plausible *list position* in Roman numerals and a
plausible letter token:

* ``(i)``, ``(v)``, ``(x)`` -- single characters that are also small Roman
  numerals -- are ambiguous;
* ``(ii)`` and ``(xx)`` -- doubled characters that are also small Roman
  numerals -- are ambiguous, being both a numeral and a legitimate
  post-``(z)`` double letter;
* other small Roman numerals such as ``(iv)`` and ``(viii)`` are
  unambiguously Roman, because the double-letter convention only ever
  doubles a single character;
* ``(c)``, ``(d)``, ``(l)``, ``(m)``, ``(cc)`` and the like are treated as
  letters. They are formally Roman numerals for 100, 500, 50, 1000 and 200,
  but no enumerated list reaches those positions, so reading them as Roman
  would be perverse.
"""

from __future__ import annotations

import re

from .models import EnumeratorKind

#: Characters that can appear in a lowercase Roman numeral.
_ROMAN_CHARS = frozenset("ivxlcdm")

#: Highest list position for which a Roman reading is plausible. Enumerated
#: points in the AI Act do not come close to this bound.
_MAX_ROMAN_POSITION = 30


def _roman_positions(limit: int) -> frozenset[str]:
    """Lowercase Roman numerals for 1..limit."""
    numerals = (
        (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"),
        (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
        (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
    )
    out: set[str] = set()
    for number in range(1, limit + 1):
        remainder, text = number, ""
        for value, symbol in numerals:
            while remainder >= value:
                text += symbol
                remainder -= value
        out.add(text)
    return frozenset(out)


#: Roman numerals plausible as list positions, e.g. "i".."xxx".
_ROMAN_POSITIONS = _roman_positions(_MAX_ROMAN_POSITION)

#: Tokens readable as either a letter point or a Roman list position: a
#: single character, or the same character doubled per the post-"(z)"
#: convention.
_AMBIGUOUS_TOKENS = frozenset(
    token
    for token in _ROMAN_POSITIONS
    if len(token) == 1 or (len(token) == 2 and token[0] == token[1])
)

#: Depth assigned to letter points and to ambiguous letter/Roman tokens.
_LETTER_DEPTH = 2
#: Depth assigned to unambiguous Roman points, which nest inside letters.
_ROMAN_DEPTH = 3

#: Ordered, non-alphabetic patterns. Checked before the alpha classifier.
_PATTERNS: tuple[tuple[str, EnumeratorKind, int], ...] = (
    (r"^(ANNEX\s+[IVXLCDM]+)\b", "annex", 0),
    (r"^(Section\s+[A-Z]\.)", "section", 0),
    (r"^(\d+[a-z]?\.)(?=\s|$)", "arabic", 1),
    (r"^(\(\d+\))(?=\s|$)", "parenthesized", 1),
)

_COMPILED = tuple(
    (re.compile(pattern), kind, depth) for pattern, kind, depth in _PATTERNS
)

#: Parenthesised lowercase token, classified by :func:`_classify_alpha`.
_ALPHA = re.compile(r"^(\(([a-z]{1,5})\))(?=\s|$)")


class DerivedEnumerator:
    """Result of inferring an enumerator from a block's leading text."""

    __slots__ = ("depth", "is_ambiguous", "kind", "token")

    def __init__(
        self,
        token: str | None,
        kind: EnumeratorKind | None,
        depth: int | None,
        is_ambiguous: bool,
    ) -> None:
        self.token = token
        self.kind = kind
        self.depth = depth
        self.is_ambiguous = is_ambiguous

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"DerivedEnumerator(token={self.token!r}, kind={self.kind!r}, "
            f"depth={self.depth!r}, is_ambiguous={self.is_ambiguous!r})"
        )


_NONE = DerivedEnumerator(None, None, None, False)


def _classify_alpha(token: str, inner: str) -> DerivedEnumerator:
    """Classify a parenthesised lowercase token such as ``(a)`` or ``(iv)``."""
    if not set(inner) <= _ROMAN_CHARS:
        # Contains a non-Roman character, so it can only be a letter point.
        return DerivedEnumerator(token, "letter", _LETTER_DEPTH, False)

    if inner in _AMBIGUOUS_TOKENS:
        # Readable as either a letter point or a small Roman numeral.
        return DerivedEnumerator(
            token, "letter_or_roman", _LETTER_DEPTH, True
        )

    if inner in _ROMAN_POSITIONS:
        return DerivedEnumerator(token, "roman", _ROMAN_DEPTH, False)

    # All-Roman characters but not a plausible list position, e.g. "(c)".
    return DerivedEnumerator(token, "letter", _LETTER_DEPTH, False)


def infer_enumerator(text: str) -> DerivedEnumerator:
    """Infer the leading enumerator of ``text``.

    Returns an all-``None`` result for unnumbered continuations and headings,
    which is the honest answer: the source gives no enumeration to read.

    >>> infer_enumerator("2. This Regulation lays down:").kind
    'arabic'
    >>> infer_enumerator("(a) harmonised rules").kind
    'letter'
    >>> infer_enumerator("(iv) a point").kind
    'roman'
    >>> e = infer_enumerator("(i) a point")
    >>> e.kind, e.is_ambiguous
    ('letter_or_roman', True)
    >>> infer_enumerator("An unnumbered continuation.").kind is None
    True
    """
    stripped = text.lstrip()
    if not stripped:
        return _NONE

    for regex, kind, depth in _COMPILED:
        match = regex.match(stripped)
        if match is not None:
            return DerivedEnumerator(match.group(1), kind, depth, False)

    alpha = _ALPHA.match(stripped)
    if alpha is not None:
        return _classify_alpha(alpha.group(1), alpha.group(2))

    return _NONE
