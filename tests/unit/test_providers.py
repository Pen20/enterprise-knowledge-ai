"""Offline tests for interchangeable AI providers."""

import json

import pytest

from enterprise_knowledge.providers.ollama import OllamaProvider
from enterprise_knowledge.agents.hybrid_rag import generate_claims


class FakeResponse:

    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def provider(post=None, get=None):

    return OllamaProvider(
        url="http://localhost:11434",
        embedding_model="nomic-embed-text",
        llm_model="qwen2.5:3b",
        post_json=post,
        get=get,
    )


def test_model_digest():

    def fake_get(url, timeout):
        assert url.endswith("/api/tags")
        assert timeout == 30

        return FakeResponse({
            "models": [{
                "name": "nomic-embed-text:latest",
                "digest": "model-digest",
            }]
        })

    assert provider(get=fake_get).model_digest() == "model-digest"


def test_missing_model():

    p = provider(
        get=lambda *a, **k: FakeResponse({"models": []})
    )

    with pytest.raises(RuntimeError):
        p.model_digest()


def test_embedding_request():

    def fake_post(url, payload):

        assert url.endswith("/api/embed")
        assert payload["model"] == "nomic-embed-text"
        assert payload["input"] == "search_query: risk"
        assert payload["truncate"] is False
        assert payload["keep_alive"] == 0

        return {"embeddings": [[0.1] * 768]}

    vector = provider(post=fake_post).embed_query("risk")

    assert len(vector) == 768


def test_invalid_embedding_dimensions():

    p = provider(
        post=lambda *a, **k: {
            "embeddings": [[0.1] * 10]
        }
    )

    with pytest.raises(ValueError):
        p.embed_query("risk")


def test_generation_request():

    def fake_post(url, payload, timeout):

        assert url.endswith("/api/generate")
        assert payload["model"] == "qwen2.5:3b"
        assert payload["format"] == "json"
        assert payload["stream"] is False
        assert payload["keep_alive"] == 0
        assert payload["options"]["temperature"] == 0
        assert payload["options"]["num_ctx"] == 4096
        assert payload["options"]["num_predict"] == 350
        assert timeout == 600

        return {
            "response": json.dumps({"claims": []})
        }

    result = provider(post=fake_post).generate_json("Question")

    assert result == {"claims": []}


@pytest.mark.parametrize(
    "response",
    [
        {"response": "invalid-json"},
        {"response": "[]"},
        {
            "done_reason": "length",
            "response": '{"claims": []}',
        },
    ],
)
def test_invalid_generation(response):

    p = provider(
        post=lambda *a, **k: response
    )

    assert p.generate_json("Question") is None


def test_generation_provider_injection():

    class FakeProvider:

        def generate_json(self, prompt):

            assert "Only test evidence" in prompt
            assert "What is risk?" in prompt

            return {
                "claims": [{
                    "dataset_id": "eu_ai_act",
                    "text": "Test claim",
                    "source_ids": ["S1"],
                }]
            }

    evidence = [{
        "reference_id": "S1",
        "dataset_id": "eu_ai_act",
        "title": "Article test",
        "text": "Only test evidence",
    }]

    claims = generate_claims(
        "What is risk?",
        evidence,
        provider=FakeProvider(),
    )

    assert len(claims) == 1
    assert claims[0]["source_ids"] == ["S1"]
