"""Tests for embedding selection and vector compatibility."""

from unittest.mock import Mock

import pytest

from enterprise_knowledge.config import load_settings
from enterprise_knowledge.agents import hybrid_rag

from enterprise_knowledge.providers.titan import (
    TitanEmbeddingProvider,
)


def test_local_embedding_defaults(tmp_path):

    settings = load_settings(tmp_path, environ={})

    assert settings.embedding_provider == "ollama"
    assert settings.embedding_dimensions == 768
    assert settings.collection == (
        "enterprise_knowledge_nomic_v1"
    )


def test_titan_embedding_defaults(tmp_path):

    settings = load_settings(
        tmp_path,
        environ={
            "EKA_EMBEDDING_PROVIDER": "bedrock",
        },
    )

    assert settings.embedding_provider == "bedrock"
    assert settings.embedding_dimensions == 1024
    assert settings.collection == (
        "enterprise_knowledge_titan_v1"
    )


@pytest.mark.parametrize(
    "provider",
    ["invalid", "unknown", ""],
)
def test_invalid_embedding_provider(tmp_path, provider):

    with pytest.raises(ValueError):

        load_settings(
            tmp_path,
            environ={
                "EKA_EMBEDDING_PROVIDER": provider,
            },
        )


@pytest.mark.parametrize(
    "provider,collection",
    [
        ("bedrock", "enterprise_knowledge_nomic_v1"),
        ("bedrock", "unknown-collection"),
        ("ollama", "enterprise_knowledge_titan_v1"),
    ],
)
def test_incompatible_collections(
    tmp_path,
    provider,
    collection,
):

    with pytest.raises(ValueError):

        load_settings(
            tmp_path,
            environ={
                "EKA_EMBEDDING_PROVIDER": provider,
                "EKA_QDRANT_COLLECTION": collection,
            },
        )


def test_ollama_factory(monkeypatch, tmp_path):

    settings = load_settings(tmp_path, environ={})

    monkeypatch.setattr(
        hybrid_rag, "SETTINGS", settings
    )

    factory = Mock()

    monkeypatch.setattr(
        hybrid_rag, "create_ollama_provider", factory
    )

    assert (
        hybrid_rag.create_embedding_provider()
        is factory.return_value
    )

    factory.assert_called_once_with()


def test_titan_factory(monkeypatch, tmp_path):

    settings = load_settings(
        tmp_path,
        environ={
            "EKA_EMBEDDING_PROVIDER": "bedrock",
        },
    )

    monkeypatch.setattr(
        hybrid_rag, "SETTINGS", settings
    )

    client_factory = Mock()

    monkeypatch.setattr(
        "boto3.client", client_factory
    )

    provider = hybrid_rag.create_embedding_provider()

    assert isinstance(provider, TitanEmbeddingProvider)
    assert provider.client is client_factory.return_value

    assert client_factory.call_args.args == (
        "bedrock-runtime",
    )


def test_mixed_generation_embedding_modes(tmp_path):

    settings = load_settings(
        tmp_path,
        environ={
            "EKA_GENERATION_PROVIDER": "bedrock",
            "EKA_EMBEDDING_PROVIDER": "ollama",
        },
    )

    assert settings.generation_provider == "bedrock"
    assert settings.embedding_provider == "ollama"
    assert settings.embedding_dimensions == 768


@pytest.fixture
def retrieval(monkeypatch, tmp_path):

    settings = load_settings(tmp_path, environ={})

    monkeypatch.setattr(
        hybrid_rag, "SETTINGS", settings
    )

    retriever = object.__new__(
        hybrid_rag.HybridRetriever
    )

    retriever.by_id = {
        "c1": {
            "dataset_id": "eu_ai_act",
            "chunk_sha256": "test-hash",
        }
    }

    payload = {
        "chunk_id": "c1",
        "dataset_id": "eu_ai_act",
        "chunk_sha256": "test-hash",
        "embedding_model_digest": "test-digest",
        "embedding_dimensions": 768,
    }

    query = Mock(return_value={
        "result": {
            "points": [
                {"payload": payload}
            ]
        }
    })

    monkeypatch.setattr(
        hybrid_rag, "query_points", query
    )

    return retriever, query, payload


@pytest.mark.parametrize(
    "vector",
    [
        [1.0] * 1024,
        [0.0] * 768,
        [float("nan")] * 768,
        [True] * 768,
        [float("inf")] * 768,
    ],
)
def test_invalid_vector_rejected_before_network(
    retrieval,
    vector,
):

    retriever, query, _ = retrieval

    with pytest.raises(ValueError):

        retriever.dense_search(
            vector,
            "eu_ai_act",
            "test-digest",
        )

    query.assert_not_called()


def test_incompatible_embedding_identity(retrieval):

    retriever, query, _ = retrieval

    with pytest.raises(ValueError):

        retriever.dense_search(
            [1.0] * 768,
            "eu_ai_act",
            "bedrock-config-sha256:invalid",
        )

    query.assert_not_called()


@pytest.mark.parametrize(
    "key,value",
    [
        ("embedding_dimensions", 1024),
        ("embedding_model_digest", "wrong-digest"),
        ("dataset_id", "nist_ai_600_1"),
        ("chunk_sha256", "wrong-hash"),
    ],
)
def test_incompatible_payload(
    retrieval,
    key,
    value,
):

    retriever, _, payload = retrieval

    payload[key] = value

    with pytest.raises(ValueError):

        retriever.dense_search(
            [1.0] * 768,
            "eu_ai_act",
            "test-digest",
        )


def test_valid_payload(retrieval):

    retriever, query, _ = retrieval

    assert retriever.dense_search(
        [1.0] * 768,
        "eu_ai_act",
        "test-digest",
    ) == ["c1"]

    query.assert_called_once()
