"""Offline unit tests for Amazon Titan embeddings."""

import io
import json

from unittest.mock import Mock

import pytest

from enterprise_knowledge.providers.titan import (
    TitanEmbeddingProvider,
)


def valid_vector():

    return [1.0] + [0.0] * 1023


def make_provider(vector):

    client = Mock()

    stream = io.BytesIO(
        json.dumps({
            "embedding": vector
        }).encode("utf-8")
    )

    client.invoke_model.return_value = {
        "body": stream
    }

    provider = TitanEmbeddingProvider(
        client=client,
        region="eu-central-1",
    )

    return provider, client, stream


@pytest.mark.parametrize(
    "method",
    ["embed_query", "embed_document"],
)
def test_valid_embedding(method):

    provider, client, stream = make_provider(
        valid_vector()
    )

    result = getattr(provider, method)("Test text")

    assert len(result) == 1024
    assert result == valid_vector()
    assert stream.closed

    client.invoke_model.assert_called_once()

    kwargs = client.invoke_model.call_args.kwargs

    assert kwargs["modelId"] == (
        "amazon.titan-embed-text-v2:0"
    )

    request = json.loads(kwargs["body"])

    assert request == {
        "inputText": "Test text",
        "dimensions": 1024,
        "normalize": True,
    }


@pytest.mark.parametrize(
    "vector",
    [
        None,
        "invalid",
        [],
        [0.0] * 768,
        [0.0] * 1024,
        [2.0] + [0.0] * 1023,
        [float("nan")] + [0.0] * 1023,
        [float("inf")] + [0.0] * 1023,
        [True] + [0.0] * 1023,
        ["1.0"] + [0.0] * 1023,
    ],
)
def test_invalid_embedding(vector):

    provider, _, stream = make_provider(vector)

    with pytest.raises(ValueError):
        provider.embed_query("Test")

    assert stream.closed


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        None,
        123,
        "a" * 50001,
    ],
)
def test_invalid_input(text):

    provider, client, _ = make_provider(
        valid_vector()
    )

    with pytest.raises(ValueError):
        provider.embed_query(text)

    client.invoke_model.assert_not_called()


def test_stable_configuration_fingerprint():

    first, _, _ = make_provider(valid_vector())
    second, _, _ = make_provider(valid_vector())

    assert first.model_digest() == second.model_digest()

    assert first.model_digest().startswith(
        "bedrock-config-sha256:"
    )


def test_different_region_fingerprint():

    first, _, _ = make_provider(valid_vector())

    second = TitanEmbeddingProvider(
        client=Mock(),
        region="us-east-1",
    )

    assert first.model_digest() != second.model_digest()


def test_invalid_region():

    with pytest.raises(ValueError):

        TitanEmbeddingProvider(
            client=Mock(),
            region="",
        )


def test_sdk_error_propagates():

    client = Mock()

    client.invoke_model.side_effect = RuntimeError(
        "Simulated AWS failure"
    )

    provider = TitanEmbeddingProvider(
        client=client,
        region="eu-central-1",
    )

    with pytest.raises(RuntimeError):
        provider.embed_query("Test")


def test_invalid_json_closes_stream():

    client = Mock()
    stream = io.BytesIO(b"Invalid JSON")

    client.invoke_model.return_value = {
        "body": stream
    }

    provider = TitanEmbeddingProvider(
        client=client,
        region="eu-central-1",
    )

    with pytest.raises(ValueError):
        provider.embed_query("Test")

    assert stream.closed
