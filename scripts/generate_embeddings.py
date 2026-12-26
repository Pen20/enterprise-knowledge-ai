"""Generate resumable local embeddings for the MVP corpus."""

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import requests

SOURCE = Path("data/derived/mvp_v1/chunks.jsonl")
OUTPUT = Path(
    "data/derived/mvp_v1/embeddings_nomic.jsonl"
)

BASE_URL = "http://localhost:11434"
MODEL = "nomic-embed-text"
DIMENSIONS = 768
PREFIX = "search_document: "


def read_jsonl(path):
    with path.open(encoding="utf-8") as handle:
        return [
            json.loads(line)
            for line in handle
            if line.strip()
        ]


def sha256(text):
    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def validate_vector(vector):
    if len(vector) != DIMENSIONS:
        raise ValueError("Invalid vector dimensions")

    if not all(math.isfinite(x) for x in vector):
        raise ValueError("Non-finite embedding values")

    norm = math.sqrt(sum(x * x for x in vector))

    if not math.isclose(norm, 1.0, abs_tol=0.001):
        raise ValueError(f"Unexpected vector norm: {norm}")


def model_digest(session):
    response = session.get(
        f"{BASE_URL}/api/tags", timeout=30
    )
    response.raise_for_status()

    for item in response.json()["models"]:
        if item["name"] in {MODEL, MODEL + ":latest"}:
            return item["digest"]

    raise RuntimeError(f"Model not installed: {MODEL}")


def embed_batch(session, chunks):
    response = session.post(
        f"{BASE_URL}/api/embed",
        json={
            "model": MODEL,
            "input": [
                PREFIX + chunk["text"]
                for chunk in chunks
            ],
            "truncate": False,
            "keep_alive": "5m",
        },
        timeout=180,
    )

    response.raise_for_status()
    vectors = response.json()["embeddings"]

    if len(vectors) != len(chunks):
        raise ValueError("Embedding count mismatch")

    for vector in vectors:
        validate_vector(vector)

    return vectors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--batch-size", type=int, default=4)
    args = parser.parse_args()

    if not 1 <= args.batch_size <= 16:
        parser.error("Batch size must be between 1 and 16")

    chunks = read_jsonl(SOURCE)
    indexed = {}

    for chunk in chunks:
        chunk_id = chunk["chunk_id"]

        if chunk_id in indexed:
            raise ValueError(f"Duplicate chunk: {chunk_id}")

        if not chunk["text"].strip():
            raise ValueError(f"Empty chunk: {chunk_id}")

        if sha256(chunk["text"]) != chunk["chunk_sha256"]:
            raise ValueError(f"Hash mismatch: {chunk_id}")

        indexed[chunk_id] = chunk

    with requests.Session() as session:
        digest = model_digest(session)
        completed = set()

        if OUTPUT.exists():
            for record in read_jsonl(OUTPUT):
                chunk_id = record["chunk_id"]

                if chunk_id in completed:
                    raise ValueError(
                        f"Duplicate embedding: {chunk_id}"
                    )

                if chunk_id not in indexed:
                    raise ValueError(
                        f"Unknown chunk: {chunk_id}"
                    )

                original = indexed[chunk_id]

                if any(
                    record.get(key) != value
                    for key, value in original.items()
                ):
                    raise ValueError(
                        f"Changed chunk metadata: {chunk_id}"
                    )

                if (
                    record["embedding_model"] != MODEL
                    or record["embedding_model_digest"] != digest
                    or record["embedding_prefix"] != PREFIX
                    or record["embedding_dimensions"] != DIMENSIONS
                ):
                    raise ValueError(
                        "Embedding configuration mismatch"
                    )

                validate_vector(record["embedding"])
                completed.add(chunk_id)

        pending = [
            chunk for chunk in chunks
            if chunk["chunk_id"] not in completed
        ]

        print("Model:", MODEL)
        print("Model digest:", digest)
        print("Total chunks:", len(chunks))
        print("Already completed:", len(completed))
        print("Pending:", len(pending))
        print("Batch size:", args.batch_size)

        if not args.execute:
            print("Dry run: no files written.")
            return

        start = time.perf_counter()

        try:
            with OUTPUT.open("a", encoding="utf-8") as out:
                for offset in range(
                    0, len(pending), args.batch_size
                ):
                    batch = pending[
                        offset:offset + args.batch_size
                    ]

                    vectors = embed_batch(session, batch)

                    for chunk, vector in zip(
                        batch, vectors, strict=True
                    ):
                        record = {
                            **chunk,
                            "embedding_model": MODEL,
                            "embedding_model_digest": digest,
                            "embedding_prefix": PREFIX,
                            "embedding_dimensions": DIMENSIONS,
                            "embedding": vector,
                        }

                        out.write(
                            json.dumps(
                                record,
                                ensure_ascii=False,
                                allow_nan=False,
                            ) + "\n"
                        )
                        out.flush()
                        completed.add(chunk["chunk_id"])

                    elapsed = time.perf_counter() - start

                    print(
                        f"[{len(completed)}/{len(chunks)}] "
                        f"{elapsed:.1f}s elapsed",
                        flush=True,
                    )
        finally:
            try:
                session.post(
                    f"{BASE_URL}/api/embed",
                    json={
                        "model": MODEL,
                        "input": "",
                        "keep_alive": 0,
                    },
                    timeout=30,
                ).raise_for_status()
            except requests.RequestException:
                print("Warning: model unload not confirmed.")

        print("Completed:", len(completed))
        print("Output:", OUTPUT)
        print(
            "Elapsed seconds:",
            round(time.perf_counter() - start, 2),
        )


if __name__ == "__main__":
    main()
