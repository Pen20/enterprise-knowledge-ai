"""Amazon Titan Text Embeddings V2 provider."""

import hashlib
import json
import math


class TitanEmbeddingProvider:

    MODEL_ID = "amazon.titan-embed-text-v2:0"
    DIMENSIONS = 1024

    def __init__(self, *, client, region):

        if not isinstance(region, str) or not region.strip():
            raise ValueError("Invalid AWS region")

        self.client = client
        self.region = region

    def model_digest(self):
        """Return a configuration fingerprint, not a model artifact hash."""

        configuration = {
            "provider": "amazon-bedrock",
            "model_id": self.MODEL_ID,
            "region": self.region,
            "dimensions": self.DIMENSIONS,
            "normalize": True,
            "input_prefix": "",
            "schema_version": 1,
        }

        canonical = json.dumps(
            configuration,
            sort_keys=True,
            separators=(",", ":"),
        )

        digest = hashlib.sha256(
            canonical.encode("utf-8")
        ).hexdigest()

        return "bedrock-config-sha256:" + digest

    def embed_query(self, query):

        return self._embed(query)

    def embed_document(self, document):

        return self._embed(document)

    def _embed(self, text):

        if not isinstance(text, str) or not text.strip():
            raise ValueError("Embedding input must not be empty")

        if len(text) > 50000:
            raise ValueError("Embedding input exceeds character limit")

        response = self.client.invoke_model(
            modelId=self.MODEL_ID,
            contentType="application/json",
            accept="application/json",
            body=json.dumps({
                "inputText": text,
                "dimensions": self.DIMENSIONS,
                "normalize": True,
            }),
        )

        body = response["body"]

        try:
            payload = json.loads(body.read())
        finally:
            body.close()

        vector = payload.get("embedding")

        if not isinstance(vector, list):
            raise ValueError("Embedding must be a list")

        if len(vector) != self.DIMENSIONS:
            raise ValueError("Invalid embedding dimensions")

        for value in vector:

            if (
                type(value) not in {int, float}
                or not math.isfinite(value)
            ):
                raise ValueError("Invalid embedding value")

        norm = math.hypot(*vector)

        if not math.isclose(
            norm,
            1.0,
            rel_tol=1e-3,
            abs_tol=1e-3,
        ):
            raise ValueError("Embedding is not normalized")

        return [float(value) for value in vector]
