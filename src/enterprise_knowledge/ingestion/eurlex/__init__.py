"""EUR-Lex reference parser foundation.

Offline models, source integrity validation and typed errors. The HTML parser,
chunking and embeddings are not implemented here.

Provenance policy: a reference document is accepted only after its bytes,
manifest entry and provenance record agree (see ``source.load_source_ref``).
Legal source verification is recorded as ``not_performed`` throughout.
"""

from .errors import (
    CoverageError,
    EurlexError,
    IdentityError,
    IntegrityError,
    MissingSourceError,
    ParsingError,
    ProvenanceError,
    UnsafePathError,
)
from .models import (
    ContentBlock,
    DocumentVersion,
    ExplorerSourceVersion,
    LegalProvision,
    SourceAnchor,
    SourceRef,
    Table,
    TableCell,
    TableRow,
)
from .source import SourceDeclaration, load_source_ref

__all__ = [
    "ContentBlock",
    "CoverageError",
    "DocumentVersion",
    "EurlexError",
    "ExplorerSourceVersion",
    "IdentityError",
    "IntegrityError",
    "LegalProvision",
    "MissingSourceError",
    "ParsingError",
    "ProvenanceError",
    "SourceAnchor",
    "SourceDeclaration",
    "SourceRef",
    "Table",
    "TableCell",
    "TableRow",
    "UnsafePathError",
    "load_source_ref",
]
