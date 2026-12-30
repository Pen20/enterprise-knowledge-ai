"""Offline security tests for the Qdrant client."""

import pytest
import requests

from enterprise_knowledge.config import load_settings
from enterprise_knowledge.providers.qdrant import query_points


class FakeResponse:

    def __init__(self, status_code=200):
        self.status_code = status_code

    def raise_for_status(self):

        if self.status_code >= 400:
            raise requests.HTTPError("HTTP error")

    def json(self):
        return {"result": {"points": []}}


def test_secret_hidden_from_repr(tmp_path):

    settings = load_settings(
        tmp_path,
        environ={
            "EKA_QDRANT_URL": "https://example.com",
            "EKA_QDRANT_API_KEY": "fake-secret",
        },
    )

    assert settings.qdrant_api_key == "fake-secret"
    assert "fake-secret" not in repr(settings)


def test_config_rejects_secret_over_http(tmp_path):

    with pytest.raises(ValueError, match="HTTPS"):

        load_settings(
            tmp_path,
            environ={
                "EKA_QDRANT_API_KEY": "fake-secret",
            },
        )


@pytest.mark.parametrize(
    "url, key",
    [
        ("http://localhost:6333", None),
        ("https://example.com", "fake-secret"),
    ],
)
def test_query_headers(url, key):

    def fake_post(endpoint, **kwargs):

        assert endpoint.endswith(
            "/collections/test/points/query"
        )

        expected = {"api-key": key} if key else {}

        assert kwargs["headers"] == expected
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == 30

        return FakeResponse()

    result = query_points(
        url,
        "test",
        {"query": [0.1]},
        api_key=key,
        post=fake_post,
    )

    assert result["result"]["points"] == []


def test_reject_insecure_transport():

    with pytest.raises(ValueError, match="HTTPS"):

        query_points(
            "http://example.com",
            "test",
            {},
            api_key="fake-secret",
        )


def test_reject_redirect():

    with pytest.raises(
        requests.HTTPError,
        match="redirect",
    ):
        query_points(
            "https://example.com",
            "test",
            {},
            api_key="fake-secret",
            post=lambda *a, **k: FakeResponse(302),
        )


def test_unauthorized_request():

    with pytest.raises(requests.HTTPError):

        query_points(
            "https://example.com",
            "test",
            {},
            api_key="fake-secret",
            post=lambda *a, **k: FakeResponse(401),
        )
