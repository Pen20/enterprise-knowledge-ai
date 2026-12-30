"""Ollama implementation of the AI provider interfaces."""

import json


class OllamaProvider:

    def __init__(
        self,
        *,
        url,
        embedding_model,
        llm_model,
        post_json,
        get,
    ):
        self.url = url
        self.embedding_model = embedding_model
        self.llm_model = llm_model
        self.post_json = post_json
        self.get = get

    def model_digest(self):
        response = self.get(
            f"{self.url}/api/tags",
            timeout=30,
        )
        response.raise_for_status()

        for model in response.json()["models"]:

            if model["name"] in {
                self.embedding_model,
                self.embedding_model + ":latest",
            }:
                return model["digest"]

        raise RuntimeError("Embedding model not installed")

    def embed_query(self, query):
        data = self.post_json(
            f"{self.url}/api/embed",
            {
                "model": self.embedding_model,
                "input": "search_query: " + query,
                "truncate": False,
                "keep_alive": 0,
            },
        )

        vector = data["embeddings"][0]

        if len(vector) != 768:
            raise ValueError("Invalid embedding dimensions")

        return vector

    def generate_json(self, prompt):
        result = self.post_json(
            f"{self.url}/api/generate",
            {
                "model": self.llm_model,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "keep_alive": 0,
                "options": {
                    "temperature": 0,
                    "num_ctx": 4096,
                    "num_predict": 350,
                },
            },
            timeout=600,
        )

        if result.get("done_reason") == "length":
            return None

        try:
            parsed = json.loads(result["response"])

            if isinstance(parsed, dict):
                return parsed

        except (ValueError, KeyError, TypeError):
            pass

        return None
