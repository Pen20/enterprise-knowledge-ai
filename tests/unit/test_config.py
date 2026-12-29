"""Tests for environment-based configuration."""

import pytest

from enterprise_knowledge.config import load_settings


def test_local_defaults(tmp_path):
    settings = load_settings(tmp_path, environ={})

    assert settings.ollama_url == "http://localhost:11434"
    assert settings.qdrant_url == "http://localhost:6333"
    assert settings.collection == "enterprise_knowledge_nomic_v1"
    assert settings.embedding_model == "nomic-embed-text"
    assert settings.llm_model == "qwen2.5:3b"

    assert settings.chunks_path == (
        tmp_path / "data/derived/mvp_v1/chunks.jsonl"
    )


def test_custom_service_urls(tmp_path):
    settings = load_settings(
        tmp_path,
        environ={
            "EKA_OLLAMA_URL": "http://ollama:11434/",
            "EKA_QDRANT_URL": "https://qdrant.example.com/",
        },
    )

    assert settings.ollama_url == "http://ollama:11434"
    assert settings.qdrant_url == "https://qdrant.example.com"


def test_custom_models(tmp_path):
    settings = load_settings(
        tmp_path,
        environ={
            "EKA_EMBED_MODEL": "custom-embedding",
            "EKA_LLM_MODEL": "custom-llm",
            "EKA_QDRANT_COLLECTION": "custom-collection",
        },
    )

    assert settings.embedding_model == "custom-embedding"
    assert settings.llm_model == "custom-llm"
    assert settings.collection == "custom-collection"


def test_custom_corpus_path(tmp_path):
    corpus = tmp_path / "custom.jsonl"

    settings = load_settings(
        tmp_path,
        environ={"EKA_CHUNKS_PATH": str(corpus)},
    )

    assert settings.chunks_path == corpus


@pytest.mark.parametrize(
    "url",
    [
        "invalid-url",
        "ftp://localhost",
        "https://",
        "https://user:password@example.com",
        "https://example.com?token=secret",
    ],
)
def test_invalid_service_urls(tmp_path, url):
    with pytest.raises(ValueError):
        load_settings(
            tmp_path,
            environ={"EKA_QDRANT_URL": url},
        )


def test_empty_model_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        load_settings(
            tmp_path,
            environ={"EKA_LLM_MODEL": ""},
        )


def test_environment_variables(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "EKA_LLM_MODEL",
        "test-model",
    )

    settings = load_settings(tmp_path)

    assert settings.llm_model == "test-model"
