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

Source files and the existing local collection
are not modified.

If a migration is interrupted, the remote collection
may remain partially populated. The script refuses
to overwrite an existing collection.

## Validation Status

Local corpus integrity and cloud connectivity
have been validated.

Cloud migration and comparative retrieval
evaluation remain pending.

Textual integrity checks do not constitute
independent legal fidelity certification.
