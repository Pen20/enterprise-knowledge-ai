# Local vs Cloud Retrieval Evaluation

## Objective

Evaluate whether migrating the vector database
from local Qdrant to Qdrant Cloud preserves
the behavior of the Hybrid RAG retrieval pipeline.

## Experimental Design

- 9 benchmark questions
- 3 repetitions per backend
- 27 executions per backend
- 54 measured executions
- Warmup excluded
- Identical corpus and embedding configuration
- Alternating backend execution order
- Local FastAPI and Ollama for both configurations
- Qdrant Cloud hosted on AWS Frankfurt

```mermaid
flowchart TD
    A["Retrieval Benchmark"] --> B["Local Qdrant"]
    A --> C["Qdrant Cloud"]
    B --> D["Comparative Evaluation"]
    C --> D
    D --> E["Retrieval Metrics"]
    D --> F["Result Agreement"]
    D --> G["Latency Analysis"]
```

## Results

Evaluation date: 30 December 2026.

| Metric | Local | Cloud |
|---|---:|---:|
| Passed executions | 27/27 | 27/27 |
| Pass rate | 100% | 100% |
| Hit rate | 100% | 100% |
| Mean Reciprocal Rank | 1.00 | 1.00 |
| Source coverage | 100% | 100% |
| Source filtering | 100% | 100% |
| Exact reference accuracy | 100% | 100% |
| Mean latency (s) | 0.6736 | 0.7174 |
| Median latency (s) | 0.6000 | 0.7125 |

## Retrieval Agreement

| Metric | Result |
|---|---:|
| Evaluated positive pairs | 24 |
| Ordered match rate | 100% |
| Set match rate | 100% |
| Mean Jaccard similarity | 1.00 |

## Interpretation

All evaluated benchmark executions passed in both
configurations.

The observed retrieved-passage agreement was
preserved after migration to Qdrant Cloud.

Mean latency increased by 43.8 milliseconds,
approximately 6.5% relative to the local configuration.

## Limitations

- Small manually designed smoke benchmark.
- Repeated executions are not independent questions.
- Latency includes local embedding inference.
- Both FastAPI services execute locally.
- Agreement is not a measure of absolute semantic relevance.
- Legal fidelity is not independently certified.

## Reproduction

Run:

    python scripts/compare_retrieval_backends.py \
      --chunks /path/to/chunks.jsonl \
      --repeats 3

The script prompts for the Qdrant Cloud endpoint
and read-only database API key.

Detailed reports are stored locally under
reports/local/evaluation/ and excluded from Git.
