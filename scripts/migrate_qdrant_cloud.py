"""Validate and migrate Nomic embeddings to Qdrant Cloud."""

import argparse
import getpass
import hashlib
import json
import math
import uuid

from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import requests


COLLECTION = "enterprise_knowledge_nomic_v1"
DIMENSIONS = 768
BATCH_SIZE = 64
MODEL = "nomic-embed-text"
PREFIX = "search_document: "

EXPECTED_DIGEST = (
    "0a109f422b47e3a30ba2b10eca18548e944e8a23073ee3f3e947efcf3c45e59f"
)

EXPECTED_COUNTS = {
    "eu_ai_act": 529,
    "nist_ai_600_1": 155,
}

PAYLOAD_FIELDS = (
    "chunk_id",
    "dataset_id",
    "chunk_sha256",
    "unit_id",
    "unit_type",
    "verification_status",
    "embedding_model",
    "embedding_model_digest",
    "embedding_dimensions",
    "embedding_prefix",
)


def require(condition, message):

    if not condition:
        raise RuntimeError(message)


def read_jsonl(path):

    with path.open(encoding="utf-8") as handle:
        return [
            json.loads(line)
            for line in handle
            if line.strip()
        ]


def point_id(chunk_id):

    return str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        "enterprise-knowledge-ai:" + chunk_id,
    ))


def validate_vector(vector):

    require(
        len(vector) == DIMENSIONS,
        "Invalid vector dimensions",
    )

    require(
        all(
            type(value) in (float, int)
            and math.isfinite(value)
            for value in vector
        ),
        "Invalid vector values",
    )

    require(
        math.hypot(*vector) > 0,
        "Zero vector",
    )


def prepare_points(corpus_dir):

    chunks = read_jsonl(
        corpus_dir / "chunks.jsonl"
    )

    records = read_jsonl(
        corpus_dir / "embeddings_nomic.jsonl"
    )

    require(
        len(chunks) == len(records) == 684,
        "Unexpected corpus size",
    )

    originals = {
        row["chunk_id"]: row
        for row in chunks
    }

    require(
        len(originals) == len(chunks),
        "Duplicate source chunks",
    )

    points = []
    seen = set()

    for record in records:

        cid = record["chunk_id"]

        require(
            cid in originals and cid not in seen,
            f"Unexpected chunk identifier: {cid}",
        )

        original = originals[cid]

        require(
            all(
                record.get(key) == value
                for key, value in original.items()
            ),
            f"Metadata mismatch: {cid}",
        )

        actual_hash = hashlib.sha256(
            original["text"].encode("utf-8")
        ).hexdigest()

        require(
            actual_hash == record["chunk_sha256"],
            f"Text integrity failure: {cid}",
        )

        require(
            record["embedding_model"] == MODEL
            and record["embedding_model_digest"] == EXPECTED_DIGEST
            and record["embedding_dimensions"] == DIMENSIONS
            and record["embedding_prefix"] == PREFIX,
            f"Embedding configuration mismatch: {cid}",
        )

        validate_vector(record["embedding"])

        points.append({
            "id": point_id(cid),
            "vector": record["embedding"],
            "payload": {
                key: record[key]
                for key in PAYLOAD_FIELDS
            },
        })

        seen.add(cid)

    require(
        seen == set(originals),
        "Incomplete corpus coverage",
    )

    counts = Counter(
        point["payload"]["dataset_id"]
        for point in points
    )

    require(
        counts == EXPECTED_COUNTS,
        "Dataset distribution mismatch",
    )

    print("Validated points:", len(points))
    print("Sources:", dict(counts))
    print("Dimensions:", DIMENSIONS)
    print("Collection:", COLLECTION)
    print("Payload: selected metadata only")

    return points


def api(session, url, method, path, **kwargs):

    response = session.request(
        method,
        url + path,
        timeout=120,
        allow_redirects=False,
        **kwargs,
    )

    require(
        200 <= response.status_code < 300,
        f"Qdrant HTTP error: {response.status_code}",
    )

    data = response.json()

    require(
        data.get("status") == "ok",
        "Qdrant operation failed",
    )

    return data["result"]


def ensure_payload_indexes(session, url, *, collection=COLLECTION):
    """Create missing keyword indexes without replacing existing ones."""

    path = f"/collections/{collection}"

    required = (
        "dataset_id",
        "embedding_model_digest",
    )

    info = api(
        session, url, "GET", path
    )

    schema = info.get("payload_schema", {})

    # Reject incompatible existing indexes before making changes.
    for field in required:

        if field in schema:

            require(
                schema[field]["data_type"] == "keyword",
                f"Incompatible index type: {field}",
            )

    for field in required:

        if field in schema:
            print(f"Index already exists: {field}")
            continue

        result = api(
            session,
            url,
            "PUT",
            path + "/index",
            params={"wait": "true"},
            json={
                "field_name": field,
                "field_schema": "keyword",
            },
        )

        require(
            result.get("status") == "completed",
            f"Index creation not confirmed: {field}",
        )

        print(f"Keyword index created: {field}")

    info = api(
        session, url, "GET", path
    )

    schema = info.get("payload_schema", {})

    for field in required:

        require(
            schema.get(field, {}).get("data_type") == "keyword",
            f"Missing required index: {field}",
        )

    print("PAYLOAD INDEXES: VERIFIED")


def batches(points):

    for start in range(0, len(points), BATCH_SIZE):
        yield points[start:start + BATCH_SIZE]


def verify_remote(
    session, url, points, *,
    collection=COLLECTION,
    dimensions=DIMENSIONS,
    vector_validator=None,
):

    path = f"/collections/{collection}"

    info = api(
        session, url, "GET", path
    )

    config = info["config"]["params"]["vectors"]

    require(
        config["size"] == dimensions
        and config["distance"].lower() == "cosine",
        "Remote collection configuration mismatch",
    )

    count = api(
        session, url, "POST",
        path + "/points/count",
        json={"exact": True},
    )["count"]

    require(
        count == len(points),
        "Remote point count mismatch",
    )

    counts = Counter()
    verified = 0

    for batch in batches(points):

        remote = api(
            session, url, "POST",
            path + "/points",
            json={
                "ids": [p["id"] for p in batch],
                "with_payload": True,
                "with_vector": True,
            },
        )

        by_id = {
            point["id"]: point
            for point in remote
        }

        require(
            len(remote) == len(batch)
            and len(by_id) == len(batch)
            and set(by_id) == {
                p["id"] for p in batch
            },
            "Remote identifiers mismatch",
        )

        for original in batch:

            actual = by_id[original["id"]]

            require(
                actual["payload"] == original["payload"],
                "Remote payload mismatch",
            )

            vector = actual["vector"]
            (vector_validator or validate_vector)(vector)

            source = original["vector"]
            norm = math.hypot(*source)

            expected = [
                value / norm
                for value in source
            ]

            require(
                all(
                    math.isclose(
                        left,
                        right,
                        abs_tol=2e-6,
                        rel_tol=2e-5,
                    )
                    for left, right in zip(expected, vector)
                ),
                "Remote vector mismatch",
            )

            counts[actual["payload"]["dataset_id"]] += 1
            verified += 1

    require(
        counts == EXPECTED_COUNTS,
        "Remote source distribution mismatch",
    )

    print("Verified identifiers:", verified)
    print("Verified payloads:", verified)
    print("Verified vectors:", verified)
    print("Remote sources:", dict(counts))
    print("REMOTE INTEGRITY: PASSED")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--corpus-dir",
        type=Path,
        required=True,
    )

    modes = parser.add_mutually_exclusive_group()

    modes.add_argument(
        "--execute",
        action="store_true",
    )

    modes.add_argument(
        "--verify-only",
        action="store_true",
    )

    modes.add_argument(
        "--ensure-indexes",
        action="store_true",
    )

    args = parser.parse_args()

    points = prepare_points(args.corpus_dir)

    if not (
        args.execute
        or args.verify_only
        or args.ensure_indexes
    ):

        print("\nDRY RUN: PASSED")
        print("No cloud connection or data transfer.")
        return

    url = input(
        "Qdrant HTTPS Endpoint: "
    ).strip().rstrip("/")

    parsed = urlsplit(url)

    require(
        parsed.scheme == "https"
        and parsed.hostname is not None
        and parsed.hostname.endswith(".aws.cloud.qdrant.io")
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment
        and not parsed.path,
        "Invalid AWS Qdrant Cloud endpoint",
    )

    key = getpass.getpass(
        "Qdrant Database API Key: "
    ).strip()

    require(bool(key), "Missing API key")

    with requests.Session() as session:

        session.trust_env = False
        session.headers["api-key"] = key

        if args.verify_only:

            verify_remote(session, url, points)
            return

        if args.ensure_indexes:

            verify_remote(session, url, points)
            ensure_payload_indexes(session, url)
            return

        existing = api(
            session, url, "GET", "/collections"
        )

        names = {
            item["name"]
            for item in existing["collections"]
        }

        require(
            COLLECTION not in names,
            "Collection already exists. Refusing to overwrite.",
        )

        path = f"/collections/{COLLECTION}"

        created = api(
            session, url, "PUT", path,
            json={
                "vectors": {
                    "size": DIMENSIONS,
                    "distance": "Cosine",
                }
            },
        )

        require(
            created is True,
            "Collection creation not confirmed",
        )

        ensure_payload_indexes(session, url)

        uploaded = 0

        for batch in batches(points):

            result = api(
                session, url, "PUT",
                path + "/points",
                params={"wait": "true"},
                json={"points": batch},
            )

            require(
                result.get("status") == "completed",
                "Batch upload not confirmed",
            )

            uploaded += len(batch)

            print(
                f"Uploaded: {uploaded}/{len(points)}"
            )

        verify_remote(session, url, points)

        print("\nQDRANT CLOUD MIGRATION: PASSED")


if __name__ == "__main__":
    main()
