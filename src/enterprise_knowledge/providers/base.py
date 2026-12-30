"""Interfaces for interchangeable AI providers."""

from typing import Protocol


class EmbeddingProvider(Protocol):

    def model_digest(self) -> str:
        ...

    def embed_query(self, query: str) -> list[float]:
        ...


class GenerationProvider(Protocol):

    def generate_json(self, prompt: str) -> dict | None:
        ...
