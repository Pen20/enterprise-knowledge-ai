"""EU AI Act full-text extraction pipeline.

Transforms the EU AI Act Explorer provision inventory into a structured,
validated, reproducible legal-text dataset.

Provenance policy (see docs/eu_ai_act_extraction.md): every record keeps three
tiers of content strictly separated --
  1. verbatim authoritative source text   (Block.is_source_text is True)
  2. website editorial content            (Block.is_source_text is False)
  3. derived interpretation               (Block.derived_* fields, nullable)
"""

from .models import Block, FailureRecord, Provision
from .parser import ParseError, parse_provision

__all__ = [
    "Block",
    "FailureRecord",
    "ParseError",
    "Provision",
    "parse_provision",
]
