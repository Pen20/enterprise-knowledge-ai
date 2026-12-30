"""Offline tests for generation provider selection."""

from dataclasses import replace
from unittest.mock import Mock

import pytest

from enterprise_knowledge.config import load_settings

from enterprise_knowledge.agents import hybrid_rag

from enterprise_knowledge.providers.bedrock import (
    BedrockGenerationProvider,
)


def test_default_generation_provider(tmp_path):

    settings = load_settings(tmp_path, environ={})

    assert settings.generation_provider == "ollama"


def test_bedrock_configuration(tmp_path):

    settings = load_settings(
        tmp_path,
        environ={
            "EKA_GENERATION_PROVIDER": "bedrock",
            "EKA_AWS_REGION": "eu-central-1",
            "EKA_BEDROCK_LLM_MODEL": "test-model",
        },
    )

    assert settings.generation_provider == "bedrock"
    assert settings.aws_region == "eu-central-1"
    assert settings.bedrock_llm_model == "test-model"


@pytest.mark.parametrize(
    "provider",
    ["unknown", "invalid", ""],
)
def test_invalid_generation_provider(tmp_path, provider):

    with pytest.raises(ValueError):

        load_settings(
            tmp_path,
            environ={
                "EKA_GENERATION_PROVIDER": provider,
            },
        )


def test_local_provider_factory(monkeypatch):

    settings = replace(
        hybrid_rag.SETTINGS,
        generation_provider="ollama",
    )

    monkeypatch.setattr(
        hybrid_rag,
        "SETTINGS",
        settings,
    )

    factory = Mock()

    monkeypatch.setattr(
        hybrid_rag,
        "create_ollama_provider",
        factory,
    )

    result = hybrid_rag.create_generation_provider()

    assert result is factory.return_value

    factory.assert_called_once_with()


def test_bedrock_provider_factory(monkeypatch):

    settings = replace(
        hybrid_rag.SETTINGS,
        generation_provider="bedrock",
        aws_region="eu-central-1",
        bedrock_llm_model="test-model",
    )

    monkeypatch.setattr(
        hybrid_rag,
        "SETTINGS",
        settings,
    )

    factory = Mock()

    monkeypatch.setattr(
        "boto3.client",
        factory,
    )

    result = hybrid_rag.create_generation_provider()

    assert isinstance(
        result,
        BedrockGenerationProvider,
    )

    assert result.model_id == "test-model"
    assert result.client is factory.return_value

    args, kwargs = factory.call_args

    assert args == ("bedrock-runtime",)
    assert kwargs["region_name"] == "eu-central-1"


def test_generate_claims_uses_factory(monkeypatch):

    provider = Mock()

    provider.generate_json.return_value = {
        "claims": []
    }

    factory = Mock(return_value=provider)

    monkeypatch.setattr(
        hybrid_rag,
        "create_generation_provider",
        factory,
    )

    result = hybrid_rag.generate_claims(
        "Test question",
        [],
    )

    assert result == []

    factory.assert_called_once_with()

    provider.generate_json.assert_called_once()


def test_explicit_provider_overrides_factory(monkeypatch):

    provider = Mock()

    provider.generate_json.return_value = {
        "claims": []
    }

    factory = Mock()

    monkeypatch.setattr(
        hybrid_rag,
        "create_generation_provider",
        factory,
    )

    result = hybrid_rag.generate_claims(
        "Test question",
        [],
        provider=provider,
    )

    assert result == []

    factory.assert_not_called()

    provider.generate_json.assert_called_once()
