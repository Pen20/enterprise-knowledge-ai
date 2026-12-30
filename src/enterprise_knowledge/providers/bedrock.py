"""Amazon Bedrock implementation of the generation interface."""

import json


class BedrockGenerationProvider:
    """Generate structured responses through Bedrock Converse."""

    def __init__(
        self,
        *,
        client,
        model_id,
        max_tokens=2048,
    ):
        if not isinstance(model_id, str) or not model_id.strip():
            raise ValueError("Model ID must not be empty")

        if type(max_tokens) is not int or max_tokens <= 0:
            raise ValueError("Invalid token limit")

        self.client = client
        self.model_id = model_id
        self.max_tokens = max_tokens

    def generate_json(self, prompt):

        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must not be empty")

        response = self.client.converse(
            modelId=self.model_id,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"text": prompt}
                    ],
                }
            ],
            inferenceConfig={
                "maxTokens": self.max_tokens,
                "temperature": 0.0,
            },
        )

        if not isinstance(response, dict):
            return None

        # Do not accept truncated or interrupted responses.
        if response.get("stopReason") != "end_turn":
            return None

        try:
            message = response["output"]["message"]

            if message["role"] != "assistant":
                return None

            blocks = message["content"]

            if not isinstance(blocks, list):
                return None

            texts = []

            for block in blocks:

                if not isinstance(block, dict):
                    return None

                if set(block) == {"reasoningContent"}:
                    continue

                if (
                    set(block) != {"text"}
                    or not isinstance(block["text"], str)
                ):
                    return None

                texts.append(block["text"])

            if not texts:
                return None

            parsed = json.loads("".join(texts))

            if isinstance(parsed, dict):
                return parsed

        except (ValueError, KeyError, TypeError):
            return None

        return None
