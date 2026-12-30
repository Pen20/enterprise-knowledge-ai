"""Environment-based application configuration."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    ollama_url: str
    qdrant_url: str
    collection: str
    embedding_model: str
    llm_model: str
    chunks_path: Path
    qdrant_api_key: str | None = field(
        default=None,
        repr=False,
    )
    generation_provider: str = "ollama"
    aws_region: str = "eu-central-1"
    bedrock_llm_model: str = "openai.gpt-oss-20b-1:0"


def load_settings(
    root: Path,
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Load configuration while preserving local defaults."""

    env = os.environ if environ is None else environ

    def value(name: str, default: str) -> str:
        result = env.get(name, default).strip()

        if not result:
            raise ValueError(f"{name} must not be empty")

        return result

    def service_url(name: str, default: str) -> str:
        url = value(name, default).rstrip("/")
        parsed = urlsplit(url)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(f"Invalid service URL: {name}")

        return url

    qdrant_url = service_url(
        "EKA_QDRANT_URL",
        "http://localhost:6333",
    )

    qdrant_api_key = (
        env.get("EKA_QDRANT_API_KEY", "").strip()
        or None
    )

    if (
        qdrant_api_key
        and urlsplit(qdrant_url).scheme != "https"
    ):
        raise ValueError(
            "Qdrant API key requires HTTPS"
        )

    generation_provider = value(
        "EKA_GENERATION_PROVIDER",
        "ollama",
    ).lower()

    if generation_provider not in {"ollama", "bedrock"}:
        raise ValueError("Invalid generation provider")

    return Settings(
        generation_provider=generation_provider,
        aws_region=value(
            "EKA_AWS_REGION",
            "eu-central-1",
        ),
        bedrock_llm_model=value(
            "EKA_BEDROCK_LLM_MODEL",
            "openai.gpt-oss-20b-1:0",
        ),
        ollama_url=service_url(
            "EKA_OLLAMA_URL",
            "http://localhost:11434",
        ),
        qdrant_url=qdrant_url,
        qdrant_api_key=qdrant_api_key,
        collection=value(
            "EKA_QDRANT_COLLECTION",
            "enterprise_knowledge_nomic_v1",
        ),
        embedding_model=value(
            "EKA_EMBED_MODEL",
            "nomic-embed-text",
        ),
        llm_model=value(
            "EKA_LLM_MODEL",
            "qwen2.5:3b",
        ),
        chunks_path=Path(value(
            "EKA_CHUNKS_PATH",
            str(root / "data/derived/mvp_v1/chunks.jsonl"),
        )),
    )
