# Enterprise Knowledge AI

[![CI](https://github.com/Pen20/enterprise-knowledge-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Pen20/enterprise-knowledge-ai/actions/workflows/ci.yml)

### Hybrid & Multi-Agent RAG for AI Governance

An end-to-end AI engineering project that explores
AI governance and risk management through hybrid
retrieval, supervised multi-agent orchestration,
source attribution, and local language models.

## Overview

Enterprise Knowledge AI transforms regulatory and
technical documentation into an interactive,
source-aware knowledge assistant.

The system supports document retrieval, grounded
question answering, and comparative analysis across
two AI governance knowledge sources:

- EU AI Act
- NIST AI 600-1 Generative AI Profile

This project demonstrates the complete AI engineering
lifecycle, from document acquisition and validation
to retrieval, agent orchestration, API development,
user interfaces, evaluation, and containerization.

## Key Features

- Deterministic document ingestion and extraction
- SHA-256 integrity checks and source provenance
- Source-aware document chunking
- Local embedding generation
- Qdrant vector database
- Hybrid retrieval using BM25 and dense embeddings
- Reciprocal Rank Fusion (RRF)
- Exact legal reference retrieval
- LangGraph workflow orchestration
- Supervised multi-agent question answering
- Source-aware citation validation and abstention
- Model Context Protocol (MCP) integration
- FastAPI REST API
- Streamlit interactive frontend
- JSON result export
- Execution monitoring and latency reporting
- Docker and Docker Compose deployment
- Automated CI workflow

## Application Demo

Enterprise Knowledge AI demonstrates an end-to-end
approach to building source-aware and responsible
generative AI applications for AI governance and
risk management.

### Interactive AI Governance Assistant

A Streamlit interface supporting configurable knowledge
sources and three execution modes: document retrieval,
Hybrid RAG, and supervised multi-agent orchestration.

![Interactive dashboard](docs/screenshots/dashboard.png)

### Vector Database and Semantic Search

The knowledge base is indexed in Qdrant using locally
generated Nomic Embed Text embeddings.

The collection contains 684 indexed document chunks
from the EU AI Act and NIST AI 600-1, represented
as 768-dimensional vectors with cosine similarity.

This vector store supports dense semantic retrieval
within the hybrid RAG architecture.

![Qdrant Vector Database](docs/screenshots/qdrant-vector-store.png)

### Hybrid RAG with Source Attribution

Combines dense vector search, BM25 keyword retrieval,
and Reciprocal Rank Fusion to generate answers
supported by retrieved evidence.

![Hybrid RAG](docs/screenshots/hybrid_rag.png)

### Source Evidence and Traceability

Retrieved passages are presented with citation
identifiers and source metadata, allowing users
to inspect the evidence behind generated answers.

![Source evidence](docs/screenshots/source-evidence.png)

### Execution Monitoring and Citation Validation

The application exposes workflow execution information,
request identifiers, latency metrics, citation checks,
and dataset coverage validation.

![Execution monitoring](docs/screenshots/monitoring.png)

### Responsible AI and Automated Abstention

When configured validation requirements are not
satisfied, the system can withhold the generated
answer and indicate that human review is required.

This demonstrates a fail-closed safety mechanism
rather than presenting an insufficiently supported
response as reliable.

![Automated abstention](docs/screenshots/abstention.png)

### Continuous Integration and Software Engineering

The project integrates automated testing, dependency
checks, Docker configuration validation, and image
construction through GitHub Actions.

The initial GitHub Actions CI workflow completed
successfully.

![GitHub Actions CI](docs/screenshots/ci-pipeline.png)

## System Architecture

```mermaid
flowchart TD
    A["Streamlit Web Application"] --> C["FastAPI Backend"]
    B["MCP Client"] --> M["MCP Server"]
    M --> C

    C --> R["Source Router"]
    R --> H["Hybrid Retrieval"]

    H --> V["Qdrant Vector Search"]
    H --> K["BM25 Keyword Search"]

    V --> F["Reciprocal Rank Fusion"]
    K --> F

    F --> E["Retrieved Evidence"]

    E --> G["Hybrid RAG"]
    E --> S["Agent Supervisor"]

    S --> EU["EU AI Act Agent"]
    S --> N["NIST Agent"]

    G --> L["Ollama / Qwen 2.5 3B"]
    EU --> L
    N --> L

    G --> CV["Citation Validator"]
    EU --> CV
    N --> CV

    CV --> O["Response or Abstention"]
    O --> C
```

## AWS Cloud Architecture

The project includes a cloud deployment architecture built
around AWS ECS Fargate, Amazon Bedrock, Qdrant Cloud, Amazon
ECR, S3, Terraform and GitHub Actions.

See the [AWS architecture and deployment status](docs/cloud/aws-architecture.md)
for infrastructure diagrams, security controls and validation status.

### End-to-End AWS Architecture

```mermaid
flowchart TD
    U["Users"]

    subgraph AWS["AWS Cloud - eu-central-1"]
        subgraph VPC["Amazon VPC / ECS Fargate"]
            ALB["Application Load Balancer / HTTPS"]
            FE["Streamlit Frontend"]
            API["FastAPI Backend"]
            RAG["Hybrid RAG / LangGraph"]
            CV["Citation Validation and Abstention"]

            ALB --> FE
            FE -->|"Private Service Discovery"| API
            API --> RAG
            RAG --> CV
        end

        BEDROCK["Amazon Bedrock - GPT-OSS / Titan"]
        SM["AWS Secrets Manager"]
        S3["Amazon S3 - Validated Corpus"]
        ECR["Amazon ECR"]
        IAM["AWS IAM / OIDC"]

        RAG --> BEDROCK
        SM -->|"ECS Secret Injection"| API
        ECR -.-> FE
        ECR -.-> API
    end

    U --> ALB

    Q["Qdrant Cloud - Vector Database"]
    RAG -->|"HTTPS"| Q

    subgraph CICD["Engineering and DevSecOps"]
        GH["GitHub Actions"]
        TEST["Automated Tests"]
        BUILD["Hardened Docker Builds"]
        TF["Terraform Infrastructure as Code"]

        GH --> TEST
        TEST --> BUILD
    end

    GH -->|"OIDC"| IAM
    S3 --> BUILD
    BUILD --> ECR
    TF -.-> VPC

    classDef cloud fill:#fff3df,stroke:#e69500,color:#333
    classDef ai fill:#e8f1ff,stroke:#3978c5,color:#333
    classDef security fill:#e6f5eb,stroke:#27864b,color:#333

    class ALB,BEDROCK,S3,ECR,TF cloud
    class RAG,Q,API,FE ai
    class IAM,SM,TEST,CV security
```

This diagram represents the target AWS deployment architecture.
Local RAG, Qdrant Cloud retrieval, foundational AWS infrastructure,
ECR publication and container integration have been validated.
Live Bedrock inference, Titan migration and ECS runtime activation
remain pending.

## Technology Stack

| Layer | Technology |
|---|---|
| Language | Python 3.14 |
| Document processing | PyMuPDF, lxml, Python |
| Embeddings | Nomic Embed Text |
| Vector database | Qdrant |
| Sparse retrieval | BM25 |
| Ranking fusion | Reciprocal Rank Fusion |
| Agent orchestration | LangGraph |
| Language model | Qwen 2.5 3B |
| Local inference | Ollama |
| Backend | FastAPI |
| Frontend | Streamlit |
| Agent interoperability | MCP |
| Testing | pytest |
| Containerization | Docker, Docker Compose |
| Continuous integration | GitHub Actions |

## Knowledge Base

| Dataset | Document units | Chunks |
|---|---:|---:|
| EU AI Act Explorer | 313 | 529 |
| NIST AI 600-1 | 64 | 155 |
| Total | 377 | 684 |

Embeddings contain 768 dimensions and are generated
locally using Nomic Embed Text.

The original source identifiers, URLs, verification
status, and text hashes are preserved in the corpus
metadata.

## Execution Modes

### Document Retrieval

Returns relevant passages and source metadata without
calling the generative language model.

### Hybrid RAG

Combines dense and sparse retrieval with LangGraph
orchestration and source-aware citation validation.

### Supervised Multi-Agent

A supervisor coordinates separate EU AI Act and NIST
agents. Each specialist receives evidence associated
with its respective dataset.

Citation checks validate reference identifiers,
dataset consistency, and requested source coverage.

## MCP Integration

The local MCP server exposes four tools:

| Tool | Purpose |
|---|---|
| search_eu_ai_act | Retrieve EU AI Act passages |
| search_nist | Retrieve NIST passages |
| get_legal_reference | Retrieve exact legal references |
| compare_frameworks | Generate a comparative RAG response |

The server communicates with the existing FastAPI
backend using local HTTP requests.

MCP transport: stdio.

## Repository Structure

```text
enterprise-knowledge-ai/
├── apps/
│   ├── api/
│   ├── mcp/
│   └── web/
├── src/
│   └── enterprise_knowledge/
│       ├── agents/
│       └── ingestion/
├── scripts/
├── data/
│   ├── manifests/
│   └── evaluation/
├── tests/
│   ├── fixtures/
│   └── unit/
├── docs/
├── reports/
├── .github/workflows/
├── Dockerfile
├── compose.yaml
├── requirements.runtime.txt
└── requirements.ci.txt
```

## Getting Started

### Prerequisites

- Python 3.14
- Docker and Docker Compose
- Ollama
- Qdrant
- Prepared corpus and populated Qdrant collection

The current Docker deployment uses existing local
Ollama and Qdrant services.

Required Ollama models:

```bash
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
```

Service addresses:

| Service | Address |
|---|---|
| Ollama | http://localhost:11434 |
| Qdrant | http://localhost:6333 |
| FastAPI | http://localhost:8091 |
| Streamlit | http://localhost:8501 |

Qdrant collection:

```text
enterprise_knowledge_nomic_v1
```

### Data Preparation

The data pipeline is organized around these scripts:

| Script | Function |
|---|---|
| extract_eu_act.py | EU AI Act extraction |
| inspect_nist.py | NIST PDF inspection |
| acquire_eu_ai_act_reference.py | Reference document acquisition |
| prepare_corpus.py | Corpus preparation and chunking |
| generate_embeddings.py | Local embedding generation |
| index_corpus.py | Qdrant indexing |
| evaluate_retrieval.py | Retrieval benchmark |

Raw and processed documents are maintained separately
from the application source code.

A prepared local corpus is required at:

```text
data/derived/mvp_v1/
```

After acquiring and extracting the source documents,
prepare the corpus, generate embeddings, and populate
the Qdrant collection:

```bash
python scripts/prepare_corpus.py --execute

python scripts/generate_embeddings.py \
  --batch-size 4 \
  --execute

python scripts/index_corpus.py --execute
```

The preparation and indexing commands are intended
for initialization with new outputs and a new vector
collection. Existing artifacts should be preserved.

Raw, processed, and derived datasets are excluded
from version control. Source acquisition and extraction
are required before initializing a fresh environment.

See [EU AI Act extraction documentation](docs/eu_ai_act_extraction.md)
for additional information on the ingestion process.

### Docker Deployment

Once the corpus and external services are available:

```bash
docker compose build api
docker compose up -d --no-build
docker compose ps
```

Open the application:

- Streamlit: http://localhost:8501
- API documentation: http://localhost:8091/docs

The current deployment uses host networking and
mounts the prepared corpus in read-only mode.

### API Example

```bash
curl -X POST http://localhost:8091/retrieve \
  -H "Content-Type: application/json" \
  -d '{
    "question": "What are the requirements of Article 9?",
    "source": "eu_ai_act"
  }'
```

### MCP Server

With the backend running:

```bash
PYTHONPATH=src:. python -m apps.mcp.server
```

An MCP-compatible client can launch this server
through its stdio transport.

## Testing

Create a Python virtual environment and install
the CI dependencies:

```bash
python -m venv .venv
source .venv/bin/activate

python -m pip install -r requirements.ci.txt

PYTHONPATH=src:. python -m pytest tests/unit -q
```

Latest local validation:

- 265 unit tests passed
- No broken Python dependencies
- Docker image built successfully
- Container connectivity verified
- MCP tool discovery and exact reference retrieval passed

## Retrieval Evaluation

Execute the benchmark against a running backend:

```bash
python scripts/evaluate_retrieval.py
```

Results recorded on 26 December 2026:

| Metric | Result | Evaluated cases |
|---|---:|---:|
| Benchmark pass rate | 100% | 9 |
| Hit Rate | 100% | 6 |
| Mean Reciprocal Rank | 1.00 | 6 |
| Source coverage | 100% | 8 |
| Source filtering | 100% | 8 |
| Exact reference accuracy | 100% | 5 |
| Mean successful request latency | 1.866 s | 8 |

These results were reproduced after containerization.

The benchmark is a small, manually designed smoke
evaluation and is not a general estimate of retrieval
or generation quality.

## Continuous Integration

A GitHub Actions workflow is configured to perform:

- Dependency installation and consistency checks
- Python syntax validation
- Unit testing
- Docker Compose configuration validation
- Docker image construction
- Container dependency and import checks

The initial GitHub Actions workflow completed successfully in 2 minutes and 29 seconds.

## Hardware and Inference

The MVP was developed and tested using a CPU-only
WSL environment with approximately 3.5 GiB RAM and
eight logical CPUs.

Generative responses can take several minutes on
this hardware. Document retrieval is significantly
faster.

The application does not require paid LLM APIs.

## Responsible Use

Enterprise Knowledge AI is an experimental AI engineering
project designed to support document exploration, AI
governance research, and risk management analysis.

The system promotes responsible AI through source
traceability, citation validation, evidence-based
responses, and abstention mechanisms.

AI-generated responses should be independently reviewed.
The legal fidelity of the EU AI Act corpus has not yet
been independently verified.

This application is intended for research, educational,
and demonstration purposes and does not constitute
professional legal advice.

## Author

**Motognon Wastalas d'Assise Dogbalou**

PhD researcher in Applied Data Science and Artificial
Intelligence, University of Trieste.

Interests: AI Engineering, Generative AI, Machine
Learning, Data Engineering, and MLOps.

Portfolio: https://portfolio-motognon.mathcyx.com





## Cloud Engineering and DevSecOps Validation

### Cloud CI/CD and OIDC Authentication

![Cloud CI/CD and OIDC Authentication](docs/screenshots/aws-cloud-ci.png)

### Terraform Infrastructure Validation

![Terraform Infrastructure Validation](docs/screenshots/aws-terraform-tests.png)

### Python Regression Testing

![Python Regression Testing](docs/screenshots/python-regression-tests.png)

### AWS Deployment Readiness Assessment

![AWS Deployment Readiness Assessment](docs/screenshots/aws-readiness.png)

Both hardened v2 container images passed ECR OS package vulnerability scans. The API Python dependency audit passed. The frontend Python dependency vulnerability remains under review. Live Bedrock and ECS runtime validation is pending.

## Copyright

Copyright (c) 2026 Motognon Wastalas d'Assise Dogbalou.
All rights reserved. See [LICENSE](LICENSE).
