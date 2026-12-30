"""Offline tests for resumable Titan generation."""

import json
from unittest.mock import Mock

import pytest

from scripts.generate_titan_embeddings import (
    generate,
    validate_vector,
)

from enterprise_knowledge.providers.titan import (
    TitanEmbeddingProvider,
)


@pytest.fixture
def chunks():

    return [
        {
            "chunk_id": f"chunk-{index}",
            "text": f"Document {index}",
            "dataset_id": "eu_ai_act",
        }
        for index in range(3)
    ]


@pytest.fixture
def provider():

    p = Mock(spec=TitanEmbeddingProvider)

    p.MODEL_ID = TitanEmbeddingProvider.MODEL_ID
    p.DIMENSIONS = 1024
    p.region = "eu-central-1"

    p.model_digest.return_value = "test-digest"
    p.embed_document.return_value = [1.0] + [0.0] * 1023

    return p


def test_resume(tmp_path, chunks, provider):

    assert generate(
        chunks, "corpus-hash", provider, tmp_path, 1
    ) == 1

    assert provider.embed_document.call_count == 1

    assert not (
        tmp_path / "embeddings_titan.jsonl"
    ).exists()

    assert generate(
        chunks, "corpus-hash", provider, tmp_path, 2
    ) == 3

    assert provider.embed_document.call_count == 3

    records = [
        json.loads(line)
        for line in (
            tmp_path / "embeddings_titan.jsonl"
        ).read_text().splitlines()
    ]

    assert len(records) == 3
    assert len({r["chunk_id"] for r in records}) == 3

    assert generate(
        chunks, "corpus-hash", provider, tmp_path, 3
    ) == 3

    assert provider.embed_document.call_count == 3


def test_changed_corpus_rejected(tmp_path, chunks, provider):

    generate(
        chunks, "hash-1", provider, tmp_path, 1
    )

    with pytest.raises(ValueError, match="configuration mismatch"):

        generate(
            chunks, "hash-2", provider, tmp_path, 2
        )

    assert provider.embed_document.call_count == 1


def test_interrupted_generation(tmp_path, chunks, provider):

    vector = [1.0] + [0.0] * 1023

    provider.embed_document.side_effect = [
        vector,
        RuntimeError("Simulated AWS failure"),
    ]

    with pytest.raises(RuntimeError):

        generate(
            chunks, "corpus-hash", provider, tmp_path, 3
        )

    provider.embed_document.side_effect = None

    assert generate(
        chunks, "corpus-hash", provider, tmp_path, 2
    ) == 3

    assert provider.embed_document.call_count == 4


@pytest.mark.parametrize(
    "vector",
    [
        [],
        [0.0] * 1024,
        [float("nan")] * 1024,
        [True] * 1024,
        [1.0] * 768,
        [2.0] + [0.0] * 1023,
    ],
)
def test_invalid_vectors(vector):

    with pytest.raises(ValueError):
        validate_vector(vector)
