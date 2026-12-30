"""Offline Titan migration tests."""

import json

from unittest.mock import Mock

import pytest

from scripts import migrate_titan_cloud as migration


@pytest.fixture
def corpus(tmp_path, monkeypatch):

    chunk = {
        "chunk_id": "chunk-1",
        "chunk_sha256": "test-hash",
        "dataset_id": "eu_ai_act",
        "unit_id": "article-9",
        "unit_type": "article",
        "verification_status": "legal_fidelity_not_verified",
        "text": "Test document",
    }

    monkeypatch.setattr(
        migration,
        "load_corpus",
        lambda path: ([chunk], "test-corpus-hash"),
    )

    provider = migration.TitanEmbeddingProvider(
        client=None,
        region=migration.REGION,
    )

    record = {
        **chunk,
        "embedding_model": provider.MODEL_ID,
        "embedding_model_digest": provider.model_digest(),
        "embedding_dimensions": 1024,
        "embedding_prefix": "",
        "embedding": [1.0] + [0.0] * 1023,
    }

    path = tmp_path / "embeddings.jsonl"

    return tmp_path, path, record


def test_valid_point(corpus):

    root, path, record = corpus

    path.write_text(json.dumps(record) + "\n")

    points = migration.prepare_points(root, path)

    assert len(points) == 1
    assert len(points[0]["vector"]) == 1024
    assert "text" not in points[0]["payload"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("embedding_dimensions", 768),
        ("embedding_model", "nomic-embed-text"),
        ("embedding_model_digest", "wrong-digest"),
        ("chunk_sha256", "wrong-hash"),
        ("dataset_id", "unknown"),
        ("embedding_prefix", "search_document: "),
    ],
)
def test_incompatible_metadata(corpus, field, value):

    root, path, record = corpus

    record[field] = value

    path.write_text(json.dumps(record) + "\n")

    with pytest.raises(RuntimeError):
        migration.prepare_points(root, path)


def test_wrong_dimensions(corpus):

    root, path, record = corpus

    record["embedding"] = [1.0] + [0.0] * 767

    path.write_text(json.dumps(record) + "\n")

    with pytest.raises(ValueError):
        migration.prepare_points(root, path)


def test_existing_collection_protected(monkeypatch):

    fake_api = Mock(return_value={
        "collections": [
            {"name": migration.COLLECTION},
        ],
    })

    monkeypatch.setattr(migration, "api", fake_api)

    with pytest.raises(RuntimeError, match="Refusing overwrite"):

        migration.publish(
            Mock(),
            "https://example.test",
            [],
        )

    assert fake_api.call_count == 1


def test_incomplete_embeddings(corpus):

    root, path, _ = corpus

    path.write_text("")

    with pytest.raises(RuntimeError, match="Incomplete"):

        migration.prepare_points(root, path)
