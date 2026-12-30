# Qdrant Cloud Migration

## Objective

Migrate the validated local Nomic vector index into
Qdrant Cloud while preserving document provenance,
stable point identifiers, embedding compatibility,
and retrieval integrity.

## Migration Architecture

```mermaid
flowchart TD
    A["Local corpus"] --> C["Integrity Validation"]
    B["Local Nomic Embeddings"] --> C
    C --> D{"Validation passed?"}
    D -->|No| E["Stop migration"]
    D -->|Yes| F["Create Cloud Collection"]
    F --> G["Batch Vector Upload"]
    G --> H["Remote Integrity Verification"]
    H --> I["Local vs Cloud Retrieval Evaluation"]
    I --> J["Migration Validation"]
```

## Validated Source Corpus

| Metric | Value |
|---|---:|
| Document units | 377 |
| Document chunks | 684 |
| EU AI Act chunks | 529 |
| NIST AI 600-1 chunks | 155 |
| Vector dimensions | 768 |
| Duplicate chunk IDs | 0 |

## Target Infrastructure

- Provider: AWS
- Region: eu-central-1 (Frankfurt)
- Service: Qdrant Cloud
- Collection: enterprise_knowledge_nomic_v1
- Embedding model: Nomic Embed Text
- Distance metric: Cosine

## Security and Integrity Controls

- HTTPS transport
- Database API key authentication
- No API keys stored in source code
- Refusal to overwrite existing collections
- Deterministic UUID identifiers
- SHA-256 text integrity checks
- Embedding model digest validation
- Vector dimension and numerical validity checks
- Batch-based upload
- Remote identifier, payload and vector validation

Only vectors and selected retrieval metadata are
transferred to Qdrant Cloud. Source text remains
in the application corpus.

Cosine vectors are verified after accounting
for normalization during upload.

## Execution Modes

The migration script supports:

- Default: offline dry run
- --execute: collection creation and migration
- --verify-only: read-only remote verification
- --ensure-indexes: create missing payload indexes

Source files and the existing local collection
are not modified.

If a migration is interrupted, the remote collection
may remain partially populated. The script refuses
to overwrite an existing collection.

## Validation Status

Local corpus integrity and cloud connectivity
have been validated.

Cloud migration and remote integrity verification
have been successfully completed.

All three cloud retrieval integration scenarios passed.

The comparative local versus cloud evaluation
has been completed successfully.

See [Local vs Cloud Retrieval Evaluation](retrieval-comparison.md)
for the experimental design, metrics and results.

Textual integrity checks do not constitute
independent legal fidelity certification.

## Cloud Migration Results

| Validation metric | Result |
|---|---:|
| Migrated vectors | 684/684 |
| Verified point IDs | 684/684 |
| Verified payloads | 684/684 |
| Verified normalized vectors | 684/684 |
| EU AI Act points | 529 |
| NIST AI 600-1 points | 155 |

## Cloud Integration Debugging

### Incident 1: HTTP 400 Bad Request

Filtered vector queries were rejected because
Qdrant Cloud Strict Mode required payload indexes.

Root cause:
- Missing dataset_id keyword index
- Missing embedding_model_digest keyword index

Resolution:
- Automated creation of both keyword indexes
- Added an idempotent collection maintenance mode
- Preserved Strict Mode and source filtering

### Incident 2: HTTP 403 Forbidden

A collection maintenance request was executed
using a read-only database API key.

Resolution:
- Used an authorized maintenance key
- Preserved the restricted retrieval key
- Successfully created and verified both indexes

This incident confirmed that the read-only key
could not perform the requested write operation.

## Cloud Retrieval Integration Results

| Scenario | Retrieved passages | Latency (s) | Status |
|---|---:|---:|---|
| EU AI Act Article 9 | 3 | 3.601 | PASS |
| NIST generative AI risks | 4 | 0.808 | PASS |
| Cross-framework retrieval | 4 | 0.632 | PASS |

Mean observed latency: 1.680 seconds.

These results represent three integration scenarios,
including embedding generation and document retrieval.

They do not establish comparative performance
or independent semantic relevance.

## Operational Security

The application uses a collection-scoped read-only
database API key.

Privileged credentials are reserved for indexing
and maintenance operations.

The original local collection and source corpus
remain unchanged.
