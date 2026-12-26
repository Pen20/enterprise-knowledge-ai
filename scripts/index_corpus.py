"""Validate and index the MVP corpus into Qdrant."""

import argparse
import hashlib
import json
import uuid
from collections import Counter

import requests

from generate_embeddings import (
    SOURCE,
    OUTPUT,
    MODEL,
    DIMENSIONS,
    PREFIX,
    read_jsonl,
    validate_vector,
    model_digest,
)

QDRANT_URL = "http://localhost:6333"
COLLECTION = "enterprise_knowledge_nomic_v1"
BATCH_SIZE = 64


def point_id(chunk_id):
    return str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        "enterprise-knowledge-ai:" + chunk_id,
    ))


def validate_corpus(session):
    chunks = read_jsonl(SOURCE)
    records = read_jsonl(OUTPUT)

    originals = {
        chunk["chunk_id"]: chunk
        for chunk in chunks
    }

    if len(originals) != len(chunks):
        raise ValueError("Duplicate source chunk IDs")

    if len(records) != len(chunks):
        raise ValueError("Incomplete embedding dataset")

    digest = model_digest(session)
    seen = set()

    for record in records:
        cid = record["chunk_id"]

        if cid in seen or cid not in originals:
            raise ValueError(f"Invalid chunk ID: {cid}")

        original = originals[cid]

        if any(
            record.get(key) != value
            for key, value in original.items()
        ):
            raise ValueError(f"Metadata mismatch: {cid}")

        actual_hash = hashlib.sha256(
            record["text"].encode("utf-8")
        ).hexdigest()

        if actual_hash != record["chunk_sha256"]:
            raise ValueError(f"Text hash mismatch: {cid}")

        if (
            record["embedding_model"] != MODEL
            or record["embedding_model_digest"] != digest
            or record["embedding_dimensions"] != DIMENSIONS
            or record["embedding_prefix"] != PREFIX
        ):
            raise ValueError(
                f"Embedding configuration mismatch: {cid}"
            )

        validate_vector(record["embedding"])
        seen.add(cid)

    if seen != set(originals):
        raise ValueError("Corpus coverage mismatch")

    return records


def api(session, method, path, **kwargs):
    response = session.request(
        method,
        QDRANT_URL + path,
        timeout=120,
        **kwargs,
    )

    response.raise_for_status()
    result = response.json()

    if result.get("status") != "ok":
        raise RuntimeError(result)

    return result["result"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()

    with requests.Session() as session:
        records = validate_corpus(session)

        sources = Counter(
            record["dataset_id"]
            for record in records
        )

        collections = api(
            session, "GET", "/collections"
        )

        names = {
            item["name"]
            for item in collections["collections"]
        }

        print("Validated embeddings:", len(records))
        print("Sources:", dict(sources))
        print("Collection:", COLLECTION)
        print("Dimensions:", DIMENSIONS)
        print("Distance: Cosine")

        if COLLECTION in names:
            raise RuntimeError(
                "Collection already exists. "
                "Refusing to overwrite."
            )

        if not args.execute:
            print("Dry run: no collection created.")
            return

        api(
            session,
            "PUT",
            f"/collections/{COLLECTION}",
            json={
                "vectors": {
                    "size": DIMENSIONS,
                    "distance": "Cosine",
                }
            },
        )

        for offset in range(
            0, len(records), BATCH_SIZE
        ):
            batch = records[
                offset:offset + BATCH_SIZE
            ]

            points = [
                {
                    "id": point_id(record["chunk_id"]),
                    "vector": record["embedding"],
                    "payload": {
                        key: value
                        for key, value in record.items()
                        if key != "embedding"
                    },
                }
                for record in batch
            ]

            api(
                session,
                "PUT",
                f"/collections/{COLLECTION}/points",
                params={"wait": "true"},
                json={"points": points},
            )

            print(
                f"Indexed: "
                f"{offset + len(batch)}/{len(records)}"
            )

        count = api(
            session,
            "POST",
            f"/collections/{COLLECTION}/points/count",
            json={"exact": True},
        )["count"]

        if count != len(records):
            raise RuntimeError(
                f"Point count mismatch: {count}"
            )

        for source, expected in sources.items():
            actual = api(
                session,
                "POST",
                f"/collections/{COLLECTION}/points/count",
                json={
                    "exact": True,
                    "filter": {
                        "must": [
                            {
                                "key": "dataset_id",
                                "match": {"value": source},
                            }
                        ]
                    },
                },
            )["count"]

            if actual != expected:
                raise RuntimeError(
                    f"Source count mismatch: {source}"
                )

            print(f"{source}: {actual}/{expected}")

        print("Total indexed points:", count)
        print("Indexing: PASSED")


if __name__ == "__main__":
    main()
