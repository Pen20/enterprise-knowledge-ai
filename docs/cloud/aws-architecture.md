# AWS Cloud Architecture

## Runtime Architecture

```mermaid
flowchart TD
    U["Users"] -->|"HTTPS"| ALB

    subgraph AWS["AWS - eu-central-1"]
        subgraph VPC["Amazon VPC"]
            ALB["Application Load Balancer / ACM"]
            ALB --> FE["ECS Fargate - Streamlit"]
            FE -->|"Private service discovery"| API["ECS Fargate - FastAPI"]

            API --> R["Source Router"]
            R --> H["Hybrid Retrieval"]
            H --> BM["BM25"]
            H --> DS["Dense Retrieval"]
            BM --> RRF["Reciprocal Rank Fusion"]
            DS --> RRF
            RRF --> LG["LangGraph Agent Supervisor"]
            LG --> EU["EU AI Act Agent"]
            LG --> NI["NIST Agent"]
            EU --> CV["Citation Validator"]
            NI --> CV
            CV --> OUT["Response or Abstention"]
        end

        SM["AWS Secrets Manager"] -->|"ECS secret injection"| API
        DS --> TITAN["Bedrock - Titan Embeddings"]
        EU --> LLM["Bedrock - GPT-OSS"]
        NI --> LLM
    end

    DS -->|"HTTPS"| Q["Qdrant Cloud"]
```

## Build and Delivery Architecture

```mermaid
flowchart LR
    G["GitHub Repository"] --> CI["GitHub Actions"]
    CI --> T["Automated Tests"]
    T --> B["Hardened Docker Builds"]
    S3["Private S3 Corpus"] --> B
    CI -->|"OIDC"| IAM["AWS IAM Build Role"]
    IAM --> ECR["Amazon ECR"]
    B --> ECR
    ECR --> SCAN["ECR Vulnerability Scan"]
    SCAN --> REVIEW["Security and Readiness Review"]
    REVIEW -.-> ECS["ECS Fargate Runtime"]
    TF["Terraform IaC"] --> ECS
```

## Security Controls

- Digest-pinned Docker Hardened Images.
- Non-root container execution.
- Isolated API and frontend dependencies.
- Immutable ECR image tags.
- GitHub Actions authentication using AWS OIDC.
- Private, encrypted and versioned S3 storage.
- SHA-256 corpus integrity validation.
- HTTPS and restricted client CIDRs.
- AWS Secrets Manager.
- Runtime infrastructure disabled by default.
- Citation validation and abstention.

## Implementation Status

| Component | Status |
|---|---|
| Local hybrid RAG | Validated |
| Qdrant Cloud with Nomic embeddings | Validated |
| S3 corpus storage | Validated |
| ECR image publication | Validated |
| Hardened container integration | Validated |
| ECR OS vulnerability scans (v2) | Passed |
| API Python security audit | Passed |
| Frontend Python security audit | Review required |
| AWS foundation infrastructure | Provisioned |
| Bedrock authorization | Pending |
| Titan embeddings generation | Pending |
| ECS runtime activation | Pending |
| Public HTTPS endpoint | Pending |

## Engineering Validation

- 684 document chunks.
- 529 EU AI Act chunks.
- 155 NIST AI 600-1 chunks.
- 429 passing Python unit tests.
- 11 passing mocked Terraform tests.

The diagrams describe the target AWS architecture.
Live end-to-end cloud runtime validation remains pending.
