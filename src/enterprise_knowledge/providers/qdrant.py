"""Secure HTTP client for Qdrant vector queries."""

from urllib.parse import quote, urlsplit

import requests


def query_points(
    url,
    collection,
    payload,
    *,
    api_key=None,
    timeout=30,
    post=None,
):
    """Query a Qdrant collection without following redirects."""

    parsed = urlsplit(url)

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Invalid Qdrant URL")

    if api_key and parsed.scheme != "https":
        raise ValueError("Qdrant API key requires HTTPS")

    if collection in {"", ".", ".."}:
        raise ValueError("Invalid Qdrant collection")

    headers = {}

    if api_key:
        headers["api-key"] = api_key

    endpoint = (
        f"{url.rstrip('/')}/collections/"
        f"{quote(collection, safe='')}/points/query"
    )

    post = requests.post if post is None else post

    response = post(
        endpoint,
        json=payload,
        headers=headers,
        timeout=timeout,
        allow_redirects=False,
    )

    if 300 <= response.status_code < 400:
        raise requests.HTTPError(
            "Unexpected Qdrant redirect"
        )

    response.raise_for_status()

    return response.json()
