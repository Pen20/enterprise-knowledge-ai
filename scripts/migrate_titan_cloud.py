"""Validate and migrate Titan embeddings to Qdrant Cloud."""

import argparse
import getpass

from pathlib import Path
from urllib.parse import urlsplit

import requests

from enterprise_knowledge.providers.titan import (
    TitanEmbeddingProvider,
)

from scripts.generate_titan_embeddings import (
    REGION,
    canonical,
    load_corpus,
    validate_vector,
)

from scripts.migrate_qdrant_cloud import (
    PAYLOAD_FIELDS,
    api,
    batches,
    ensure_payload_indexes,
    point_id,
    read_jsonl,
    require,
    verify_remote,
)


COLLECTION = "enterprise_knowledge_titan_v1"
DIMENSIONS = 1024


def prepare_points(corpus_dir, embeddings_path):

    chunks, _ = load_corpus(
        corpus_dir / "chunks.jsonl"
    )

    records = read_jsonl(embeddings_path)

    require(
        len(records) == len(chunks),
        "Incomplete embeddings",
    )

    provider = TitanEmbeddingProvider(
        client=None,
        region=REGION,
    )

    metadata = {
        "embedding_model": provider.MODEL_ID,
        "embedding_model_digest": provider.model_digest(),
        "embedding_dimensions": DIMENSIONS,
        "embedding_prefix": "",
    }

    originals = {
        chunk["chunk_id"]: chunk
        for chunk in chunks
    }

    seen = set()
    points = []

    for record in records:

        cid = record["chunk_id"]

        require(
            cid in originals and cid not in seen,
            "Unexpected or duplicate chunk",
        )

        expected = {
            **originals[cid],
            **metadata,
            "embedding": record["embedding"],
        }

        require(
            canonical(record) == canonical(expected),
            "Embedding metadata mismatch",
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

    return points


def verify(session, url, points):

    verify_remote(
        session,
        url,
        points,
        collection=COLLECTION,
        dimensions=DIMENSIONS,
        vector_validator=validate_vector,
    )

    info = api(
        session,
        url,
        "GET",
        f"/collections/{COLLECTION}",
    )

    schema = info.get("payload_schema", {})

    for field in (
        "dataset_id",
        "embedding_model_digest",
    ):
        require(
            schema.get(field, {}).get("data_type") == "keyword",
            f"Missing keyword index: {field}",
        )

    print("TITAN PAYLOAD INDEXES: VERIFIED")


def publish(session, url, points):

    existing = api(
        session, url, "GET", "/collections"
    )

    names = {
        item["name"]
        for item in existing["collections"]
    }

    require(
        COLLECTION not in names,
        "Titan collection already exists. Refusing overwrite.",
    )

    path = f"/collections/{COLLECTION}"

    require(
        api(
            session,
            url,
            "PUT",
            path,
            json={
                "vectors": {
                    "size": DIMENSIONS,
                    "distance": "Cosine",
                },
            },
        ) is True,
        "Collection creation not confirmed",
    )

    ensure_payload_indexes(
        session,
        url,
        collection=COLLECTION,
    )

    uploaded = 0

    for batch in batches(points):

        result = api(
            session,
            url,
            "PUT",
            path + "/points",
            params={"wait": "true"},
            json={"points": batch},
        )

        require(
            result.get("status") == "completed",
            "Upload not confirmed",
        )

        uploaded += len(batch)

        print(f"Uploaded: {uploaded}/{len(points)}")

    verify(session, url, points)

    print("TITAN CLOUD MIGRATION: PASSED")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--corpus-dir",
        type=Path,
        required=True,
    )

    parser.add_argument(
        "--embeddings-path",
        type=Path,
        default=Path(
            "data/derived/cloud_v2/embeddings_titan.jsonl"
        ),
    )

    modes = parser.add_mutually_exclusive_group()

    modes.add_argument("--plan", action="store_true")
    modes.add_argument("--execute", action="store_true")
    modes.add_argument("--verify-only", action="store_true")

    args = parser.parse_args()

    print("Collection:", COLLECTION)
    print("Dimensions:", DIMENSIONS)
    print("Distance: Cosine")

    if args.plan:

        chunks, digest = load_corpus(
            args.corpus_dir / "chunks.jsonl"
        )

        print("Expected points:", len(chunks))
        print("Corpus SHA256:", digest)
        print("MIGRATION PLAN: PASSED")
        print("No embeddings uploaded. No network requests.")

        return

    points = prepare_points(
        args.corpus_dir,
        args.embeddings_path,
    )

    print("Validated points:", len(points))

    if not (args.execute or args.verify_only):

        print("DRY RUN: PASSED")
        print("No network requests.")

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
        and not parsed.path
        and not parsed.query
        and not parsed.fragment,
        "Invalid Qdrant Cloud endpoint",
    )

    key = getpass.getpass(
        "Qdrant Database API Key: "
    ).strip()

    require(bool(key), "Missing API key")

    with requests.Session() as session:

        session.trust_env = False
        session.headers["api-key"] = key

        if args.verify_only:
            verify(session, url, points)
            return

        confirmation = input(
            f"Create {COLLECTION}? Type YES: "
        )

        if confirmation != "YES":
            print("Cancelled.")
            return

        publish(session, url, points)


if __name__ == "__main__":
    main()
