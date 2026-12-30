"""Resumable Amazon Titan embedding generation."""

import argparse
import fcntl
import hashlib
import json
import math
import sqlite3

from collections import Counter
from contextlib import closing
from pathlib import Path

from enterprise_knowledge.providers.titan import (
    TitanEmbeddingProvider,
)


EXPECTED_COUNTS = {
    "eu_ai_act": 529,
    "nist_ai_600_1": 155,
}

OUTPUT = Path("data/derived/cloud_v2")
REGION = "eu-central-1"


def canonical(value):

    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def load_corpus(path):

    raw = path.read_bytes()

    chunks = [
        json.loads(line)
        for line in raw.decode("utf-8").splitlines()
        if line.strip()
    ]

    counts = Counter(
        chunk["dataset_id"]
        for chunk in chunks
    )

    if counts != EXPECTED_COUNTS:
        raise ValueError("Unexpected dataset distribution")

    seen = set()

    for chunk in chunks:

        cid = chunk["chunk_id"]
        text = chunk["text"]

        if not isinstance(cid, str) or not cid.strip():
            raise ValueError("Invalid chunk identifier")

        if cid in seen:
            raise ValueError("Duplicate chunk identifier")

        if not isinstance(text, str) or not text.strip():
            raise ValueError("Empty chunk")

        if len(text) > 50000:
            raise ValueError("Chunk exceeds character limit")

        digest = hashlib.sha256(
            text.encode("utf-8")
        ).hexdigest()

        if digest != chunk["chunk_sha256"]:
            raise ValueError("Chunk integrity failure")

        for key in (
            "unit_id",
            "unit_type",
            "verification_status",
        ):
            if key not in chunk:
                raise ValueError(f"Missing metadata: {key}")

        seen.add(cid)

    corpus_hash = hashlib.sha256(raw).hexdigest()

    return chunks, corpus_hash


def validate_vector(vector):

    if (
        not isinstance(vector, list)
        or len(vector) != 1024
    ):
        raise ValueError("Invalid embedding dimensions")

    if not all(
        type(value) in (int, float)
        and math.isfinite(value)
        for value in vector
    ):
        raise ValueError("Invalid embedding values")

    if not math.isclose(
        math.hypot(*vector),
        1.0,
        rel_tol=1e-3,
        abs_tol=1e-3,
    ):
        raise ValueError("Embedding is not normalized")


def generate(
    chunks,
    corpus_hash,
    provider,
    output,
    max_requests,
):

    if max_requests < 1:
        raise ValueError("Request limit must be positive")

    output.mkdir(parents=True, exist_ok=True)

    metadata = {
        "embedding_model": provider.MODEL_ID,
        "embedding_model_digest": provider.model_digest(),
        "embedding_dimensions": provider.DIMENSIONS,
        "embedding_prefix": "",
    }

    manifest = canonical({
        "corpus_sha256": corpus_hash,
        "total_chunks": len(chunks),
        "region": provider.region,
        **metadata,
    })

    originals = {
        chunk["chunk_id"]: chunk
        for chunk in chunks
    }

    checkpoint = output / "titan_checkpoint.sqlite3"
    destination = output / "embeddings_titan.jsonl"

    with (output / "generation.lock").open("a") as lock:

        fcntl.flock(
            lock,
            fcntl.LOCK_EX | fcntl.LOCK_NB,
        )

        with closing(sqlite3.connect(checkpoint)) as db:

            with db:

                db.execute("""
                    CREATE TABLE IF NOT EXISTS manifest (
                        id INTEGER PRIMARY KEY CHECK(id = 1),
                        content TEXT NOT NULL
                    )
                """)

                db.execute("""
                    CREATE TABLE IF NOT EXISTS embeddings (
                        chunk_id TEXT PRIMARY KEY,
                        record TEXT NOT NULL
                    )
                """)

                existing = db.execute(
                    "SELECT content FROM manifest WHERE id = 1"
                ).fetchone()

                if existing is None:

                    if db.execute(
                        "SELECT COUNT(*) FROM embeddings"
                    ).fetchone()[0]:
                        raise ValueError("Missing checkpoint manifest")

                    db.execute(
                        "INSERT INTO manifest VALUES (1, ?)",
                        (manifest,),
                    )

                elif existing[0] != manifest:

                    raise ValueError(
                        "Checkpoint configuration mismatch"
                    )

            records = {}

            for cid, serialized in db.execute(
                "SELECT chunk_id, record FROM embeddings"
            ):

                record = json.loads(serialized)

                if cid not in originals:
                    raise ValueError("Unknown checkpoint chunk")

                expected = {
                    **originals[cid],
                    **metadata,
                    "embedding": record["embedding"],
                }

                if record != expected:
                    raise ValueError("Checkpoint metadata mismatch")

                validate_vector(record["embedding"])
                records[cid] = record

            print("Already completed:", len(records))

            if destination.exists() and len(records) != len(chunks):
                raise ValueError("Unexpected existing output")

            requests_used = 0

            for chunk in chunks:

                cid = chunk["chunk_id"]

                if cid in records:
                    continue

                if requests_used >= max_requests:
                    break

                requests_used += 1

                vector = provider.embed_document(chunk["text"])

                validate_vector(vector)

                record = {
                    **chunk,
                    **metadata,
                    "embedding": vector,
                }

                with db:
                    db.execute(
                        "INSERT INTO embeddings VALUES (?, ?)",
                        (cid, canonical(record)),
                    )

                records[cid] = record

                print(
                    f"[{len(records)}/{len(chunks)}]",
                    cid,
                    flush=True,
                )

            print("Requests this run:", requests_used)
            print("Completed:", len(records))
            print("Remaining:", len(chunks) - len(records))

            if len(records) == len(chunks):

                content = "".join(
                    canonical(records[chunk["chunk_id"]]) + "\n"
                    for chunk in chunks
                )

                if destination.exists():

                    if destination.read_text(
                        encoding="utf-8"
                    ) != content:
                        raise ValueError(
                            "Existing output differs from checkpoint"
                        )

                else:

                    temporary = destination.with_suffix(".tmp")

                    temporary.write_text(
                        content,
                        encoding="utf-8",
                    )

                    temporary.replace(destination)

                print("Output:", destination)
                print("TITAN EMBEDDING GENERATION: PASSED")

            else:
                print("CHECKPOINT SAVED: RESUME AVAILABLE")

            return len(records)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--corpus-dir",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--execute",
        action="store_true",
    )

    parser.add_argument(
        "--max-requests",
        type=int,
        default=0,
    )

    args = parser.parse_args()

    chunks, corpus_hash = load_corpus(
        args.corpus_dir / "chunks.jsonl"
    )

    provider = TitanEmbeddingProvider(
        client=None,
        region=REGION,
    )

    print("Validated chunks:", len(chunks))
    print("Corpus SHA256:", corpus_hash)
    print("Model:", provider.MODEL_ID)
    print("Dimensions:", provider.DIMENSIONS)
    print("Configuration fingerprint:", provider.model_digest())
    print("Total characters:", sum(len(c["text"]) for c in chunks))

    if not args.execute:
        print("DRY RUN: PASSED")
        print("No AWS requests. No files written.")
        return

    if not 1 <= args.max_requests <= len(chunks):
        parser.error("Provide a valid --max-requests limit")

    confirmation = input(
        f"Authorize up to {args.max_requests} potentially "
        "billable requests? Type YES: "
    )

    if confirmation != "YES":
        print("Cancelled.")
        return

    import boto3
    from botocore.config import Config

    with closing(boto3.client(
        "bedrock-runtime",
        region_name=REGION,
        config=Config(
            connect_timeout=10,
            read_timeout=120,
            retries={
                "mode": "standard",
                "total_max_attempts": 1,
            },
        ),
    )) as client:

        provider = TitanEmbeddingProvider(
            client=client,
            region=REGION,
        )

        generate(
            chunks,
            corpus_hash,
            provider,
            OUTPUT,
            args.max_requests,
        )


if __name__ == "__main__":
    main()
