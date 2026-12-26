"""Typed exceptions for the EUR-Lex reference parser.

Each category names one failure mode, so callers can distinguish wrong bytes
from wrong provenance or identity without parsing messages.
"""

from __future__ import annotations


class EurlexError(Exception):
    """Base class for every EUR-Lex reference parser failure."""


class IntegrityError(EurlexError):
    """File bytes disagree with the recorded size or SHA-256."""


class MissingSourceError(IntegrityError):
    """A reference document or the reference directory does not exist."""


class UnsafePathError(IntegrityError):
    """A path is unsafe, escapes the reference directory, or is not a regular file."""


class ProvenanceError(EurlexError):
    """Manifest or provenance metadata is missing, invalid, not accepted, or conflicting."""


class IdentityError(EurlexError):
    """The declared CELEX, document role or URL does not match the acquisition record."""


class ParsingError(EurlexError):
    """Source content cannot be parsed into the required structure."""


class CoverageError(EurlexError):
    """Parsed output does not cover the expected units, blocks or cells."""
