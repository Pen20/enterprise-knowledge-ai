"""Unit tests for Bedrock generation without AWS calls."""

from unittest.mock import Mock

import pytest

from enterprise_knowledge.providers.bedrock import (
    BedrockGenerationProvider,
)


MODEL = "openai.gpt-oss-20b-1:0"


def make_provider(response):

    client = Mock()
    client.converse.return_value = response

    provider = BedrockGenerationProvider(
        client=client,
        model_id=MODEL,
    )

    return provider, client


def make_response(content, stop_reason="end_turn"):

    return {
        "stopReason": stop_reason,
        "output": {
            "message": {
                "role": "assistant",
                "content": content,
            }
        },
    }


def test_valid_json():

    provider, client = make_provider(
        make_response([
            {"text": '{"claims": []}'}
        ])
    )

    result = provider.generate_json("Test prompt")

    assert result == {"claims": []}

    client.converse.assert_called_once_with(
        modelId=MODEL,
        messages=[
            {
                "role": "user",
                "content": [
                    {"text": "Test prompt"}
                ],
            }
        ],
        inferenceConfig={
            "maxTokens": 2048,
            "temperature": 0.0,
        },
    )


def test_reasoning_content_is_not_returned():

    provider, _ = make_provider(
        make_response([
            {
                "reasoningContent": {
                    "reasoningText": {
                        "text": "Internal reasoning"
                    }
                }
            },
            {"text": '{"claims": []}'},
        ])
    )

    assert provider.generate_json("Test") == {
        "claims": []
    }


def test_multiple_text_blocks():

    provider, _ = make_provider(
        make_response([
            {"text": '{"claims":'},
            {"text": ' []}'},
        ])
    )

    assert provider.generate_json("Test") == {
        "claims": []
    }


@pytest.mark.parametrize(
    "reason",
    [
        "max_tokens",
        "content_filtered",
        "guardrail_intervened",
        "tool_use",
        "stop_sequence",
    ],
)
def test_incomplete_response_rejected(reason):

    provider, _ = make_provider(
        make_response(
            [{"text": '{"claims": []}'}],
            stop_reason=reason,
        )
    )

    assert provider.generate_json("Test") is None


@pytest.mark.parametrize(
    "text",
    [
        "Not JSON",
        '{"claims":',
        "[]",
        "null",
        '"answer"',
        '```json\n{"claims": []}\n```',
    ],
)
def test_invalid_json_rejected(text):

    provider, _ = make_provider(
        make_response([
            {"text": text}
        ])
    )

    assert provider.generate_json("Test") is None


@pytest.mark.parametrize(
    "response",
    [
        {},
        None,
        {"stopReason": "end_turn"},
        make_response([]),
        make_response([{"toolUse": {}}]),
        make_response([{"text": None}]),
    ],
)
def test_invalid_response_structure(response):

    provider, _ = make_provider(response)

    assert provider.generate_json("Test") is None


def test_empty_prompt_rejected():

    provider, client = make_provider({})

    with pytest.raises(ValueError):
        provider.generate_json(" ")

    client.converse.assert_not_called()


def test_invalid_model_id():

    with pytest.raises(ValueError):
        BedrockGenerationProvider(
            client=Mock(),
            model_id="",
        )


@pytest.mark.parametrize(
    "limit",
    [0, -1, True, 1.5],
)
def test_invalid_token_limit(limit):

    with pytest.raises(ValueError):
        BedrockGenerationProvider(
            client=Mock(),
            model_id=MODEL,
            max_tokens=limit,
        )


def test_sdk_error_is_not_silently_ignored():

    client = Mock()
    client.converse.side_effect = RuntimeError(
        "Simulated service failure"
    )

    provider = BedrockGenerationProvider(
        client=client,
        model_id=MODEL,
    )

    with pytest.raises(RuntimeError):
        provider.generate_json("Test")
