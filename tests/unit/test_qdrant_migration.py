"""Offline validation tests for Qdrant Cloud migration."""

import copy
import hashlib
import math
import sys
import uuid

import pytest

from scripts import migrate_qdrant_cloud as migration


@pytest.fixture
def corpus(monkeypatch):

    chunks = []
    embeddings = []

    for index in range(684):

        text = f"Document test {index}"

        chunk = {
            "chunk_id": f"chunk-{index}",
            "dataset_id": (
                "eu_ai_act"
                if index < 529
                else "nist_ai_600_1"
            ),
            "unit_id": f"unit-{index}",
            "unit_type": "test",
            "verification_status": "not_verified",
            "text": text,
            "chunk_sha256": hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest(),
        }

        chunks.append(chunk)

        embeddings.append({
            **chunk,
            "embedding": [0.1] * 768,
            "embedding_model": migration.MODEL,
            "embedding_model_digest": migration.EXPECTED_DIGEST,
            "embedding_dimensions": 768,
            "embedding_prefix": migration.PREFIX,
        })

    def fake_read(path):

        if path.name == "chunks.jsonl":
            return chunks

        return embeddings

    monkeypatch.setattr(
        migration,
        "read_jsonl",
        fake_read,
    )

    return chunks, embeddings


def test_prepare_points(corpus, tmp_path):

    points = migration.prepare_points(tmp_path)

    assert len(points) == 684
    assert len({p["id"] for p in points}) == 684

    expected_id = str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        "enterprise-knowledge-ai:chunk-0",
    ))

    assert points[0]["id"] == expected_id
    assert "text" not in points[0]["payload"]
    assert "embedding" not in points[0]["payload"]
    assert len(points[0]["vector"]) == 768


def test_reject_duplicate(corpus, tmp_path):

    _, embeddings = corpus
    embeddings[1] = embeddings[0]

    with pytest.raises(RuntimeError):
        migration.prepare_points(tmp_path)


def test_reject_corrupted_text_hash(corpus, tmp_path):

    chunks, embeddings = corpus

    chunks[0]["chunk_sha256"] = "invalid"
    embeddings[0]["chunk_sha256"] = "invalid"

    with pytest.raises(
        RuntimeError,
        match="Text integrity",
    ):
        migration.prepare_points(tmp_path)


def test_reject_wrong_model_digest(corpus, tmp_path):

    _, embeddings = corpus

    embeddings[0]["embedding_model_digest"] = "wrong"

    with pytest.raises(
        RuntimeError,
        match="Embedding configuration",
    ):
        migration.prepare_points(tmp_path)


@pytest.mark.parametrize(
    "vector",
    [
        [0.1] * 10,
        [0.0] * 768,
        [float("nan")] * 768,
        [float("inf")] * 768,
    ],
)
def test_reject_invalid_vectors(vector):

    with pytest.raises(RuntimeError):
        migration.validate_vector(vector)


def test_dry_run_no_network(
    corpus, tmp_path, monkeypatch, capsys
):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate_qdrant_cloud.py",
            "--corpus-dir",
            str(tmp_path),
        ],
    )

    def forbidden_session(*args, **kwargs):
        pytest.fail("Dry run attempted network access")

    monkeypatch.setattr(
        migration.requests,
        "Session",
        forbidden_session,
    )

    migration.main()

    assert "DRY RUN: PASSED" in capsys.readouterr().out


@pytest.fixture
def remote_case(monkeypatch):

    points = [{
        "id": migration.point_id("chunk-0"),
        "vector": [0.2] * 768,
        "payload": {
            "chunk_id": "chunk-0",
            "dataset_id": "eu_ai_act",
        },
    }]

    remote = copy.deepcopy(points)

    norm = math.hypot(*points[0]["vector"])

    remote[0]["vector"] = [
        value / norm
        for value in points[0]["vector"]
    ]

    state = {
        "config": {
            "size": 768,
            "distance": "Cosine",
        },
        "count": 1,
        "points": remote,
    }

    monkeypatch.setattr(
        migration,
        "EXPECTED_COUNTS",
        {"eu_ai_act": 1},
    )

    def fake_api(session, url, method, path, **kwargs):

        if path.endswith("/points/count"):
            return {"count": state["count"]}

        if path.endswith("/points"):
            return state["points"]

        return {
            "config": {
                "params": {
                    "vectors": state["config"]
                }
            }
        }

    monkeypatch.setattr(migration, "api", fake_api)

    return points, state


def test_remote_integrity(remote_case):

    points, _ = remote_case

    migration.verify_remote(
        None,
        "https://example.com",
        points,
    )


@pytest.mark.parametrize(
    "failure",
    ["count", "config", "id", "payload", "vector"],
)
def test_remote_integrity_failure(
    remote_case, failure
):

    points, state = remote_case

    if failure == "count":
        state["count"] = 2

    elif failure == "config":
        state["config"]["size"] = 10

    elif failure == "id":
        state["points"][0]["id"] = "wrong-id"

    elif failure == "payload":
        state["points"][0]["payload"]["dataset_id"] = "wrong"

    elif failure == "vector":
        state["points"][0]["vector"][0] = 0.8

    with pytest.raises(RuntimeError):
        migration.verify_remote(
            None,
            "https://example.com",
            points,
        )


def test_api_rejects_redirect():

    class FakeResponse:
        status_code = 302

    class FakeSession:

        def request(self, *args, **kwargs):

            assert kwargs["allow_redirects"] is False

            return FakeResponse()

    with pytest.raises(
        RuntimeError,
        match="HTTP error: 302",
    ):
        migration.api(
            FakeSession(),
            "https://example.com",
            "GET",
            "/collections",
        )


def test_existing_collection_not_overwritten(
    tmp_path, monkeypatch
):

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate_qdrant_cloud.py",
            "--corpus-dir",
            str(tmp_path),
            "--execute",
        ],
    )

    monkeypatch.setattr(
        migration,
        "prepare_points",
        lambda path: [],
    )

    monkeypatch.setattr(
        "builtins.input",
        lambda prompt: (
            "https://test.eu-central-1.aws.cloud.qdrant.io"
        ),
    )

    monkeypatch.setattr(
        migration.getpass,
        "getpass",
        lambda prompt: "fake-key",
    )

    calls = []

    def fake_api(session, url, method, path, **kwargs):

        calls.append((method, path))

        return {
            "collections": [{
                "name": migration.COLLECTION
            }]
        }

    monkeypatch.setattr(migration, "api", fake_api)

    with pytest.raises(
        RuntimeError,
        match="Refusing to overwrite",
    ):
        migration.main()

    assert calls == [("GET", "/collections")]
