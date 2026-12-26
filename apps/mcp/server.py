"""Local MCP interface for Enterprise Knowledge AI."""

import re
from typing import Literal

import requests
from mcp.server.fastmcp import FastMCP

API_URL = "http://127.0.0.1:8091"

mcp = FastMCP("Enterprise Knowledge AI")


def call_backend(endpoint: str, payload: dict) -> dict:
    """Call the existing local FastAPI backend."""

    try:
        with requests.Session() as session:
            session.trust_env = False

            response = session.post(
                f"{API_URL}/{endpoint}",
                json=payload,
                timeout=(5, 600),
                allow_redirects=False,
            )

            if response.status_code != 200:
                raise RuntimeError(
                    f"Backend HTTP {response.status_code}"
                )

            return response.json()

    except requests.RequestException as exc:
        raise RuntimeError(
            "Local backend unavailable or request timed out."
        ) from exc


@mcp.tool()
def search_eu_ai_act(question: str) -> dict:
    """Retrieve EU AI Act passages with source provenance."""

    return call_backend(
        "retrieve",
        {
            "question": question,
            "source": "eu_ai_act",
        },
    )


@mcp.tool()
def search_nist(question: str) -> dict:
    """Retrieve NIST AI 600-1 passages with PDF references."""

    return call_backend(
        "retrieve",
        {
            "question": question,
            "source": "nist_ai_600_1",
        },
    )


@mcp.tool()
def get_legal_reference(
    unit_type: Literal["article", "recital", "annex"],
    number: str,
) -> dict:
    """Retrieve an exact EU AI Act reference, such as Article 9."""

    number = number.strip().lower()

    if not re.fullmatch(r"[0-9]+[a-z]?", number):
        raise ValueError("Invalid legal reference number.")

    result = search_eu_ai_act(
        f"Explain {unit_type} {number}"
    )

    expected = f"{unit_type}-{number}"
    evidence = result.get("evidence", [])

    if not evidence or any(
        item.get("unit_id") != expected
        or item.get("dataset_id") != "eu_ai_act"
        for item in evidence
    ):
        raise RuntimeError(
            f"Exact legal reference not retrieved: {expected}"
        )

    return result


@mcp.tool()
def compare_frameworks(question: str) -> dict:
    """Compare EU AI Act and NIST using cited RAG answers."""

    return call_backend(
        "ask",
        {
            "question": question,
            "source": "both",
            "mode": "hybrid",
        },
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
