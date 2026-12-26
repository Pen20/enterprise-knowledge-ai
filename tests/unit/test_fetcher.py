"""Tests for retry, backoff and rate limiting.

A fake session keeps these tests offline and instant; monkeypatching
``time.sleep`` keeps the backoff from actually waiting.
"""

from __future__ import annotations

import pytest
import requests

from enterprise_knowledge.ingestion.eu_ai_act import fetcher as fetcher_module
from enterprise_knowledge.ingestion.eu_ai_act.fetcher import (
    Fetcher,
    FetchError,
    FetchPolicy,
)


class FakeResponse:
    def __init__(self, status: int, body: bytes = b"<html></html>", **headers):
        self.status_code = status
        self.content = body
        self.headers = dict(headers)


class FakeSession:
    """Returns queued responses, or raises queued exceptions, in order."""

    def __init__(self, queue):
        self.queue = list(queue)
        self.calls: list[str] = []
        self.headers: dict[str, str] = {}

    def get(self, url, timeout=None):
        self.calls.append(url)
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture(autouse=True)
def no_sleeping(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(fetcher_module.time, "sleep", slept.append)
    return slept


def make(queue, **policy_kwargs):
    policy = FetchPolicy(min_interval=0.0, jitter=0.0, **policy_kwargs)
    return Fetcher(policy=policy, session=FakeSession(queue))


def test_successful_fetch_returns_content_and_provenance():
    f = make([FakeResponse(200, b"<html>x</html>", ETag='"abc"',
                           **{"Last-Modified": "Tue, 10 Nov 2026 00:00:00 GMT"})])
    result = f.fetch("article-1")
    assert result.status == 200
    assert result.content == b"<html>x</html>"
    assert result.etag == '"abc"'
    assert result.last_modified == "Tue, 10 Nov 2026 00:00:00 GMT"
    assert result.attempts == 1


def test_429_is_retried_then_succeeds():
    """Observed live behaviour: CloudFront burst-limits, then allows."""
    f = make([FakeResponse(429), FakeResponse(429), FakeResponse(200)])
    result = f.fetch("article-1")
    assert result.status == 200
    assert result.attempts == 3


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_transient_server_errors_are_retried(status):
    f = make([FakeResponse(status), FakeResponse(200)])
    assert f.fetch("article-1").attempts == 2


def test_network_exceptions_are_retried():
    f = make([requests.ConnectionError("reset"), FakeResponse(200)])
    assert f.fetch("article-1").attempts == 2


def test_404_is_not_retried():
    """A missing provision is a real failure, not a transient one."""
    session_queue = [FakeResponse(404), FakeResponse(200)]
    f = make(session_queue)
    with pytest.raises(FetchError) as excinfo:
        f.fetch("article-999")
    assert excinfo.value.status == 404
    assert excinfo.value.attempts == 1
    # The second queued response was never consumed.
    assert len(f.session.queue) == 1


def test_retry_budget_is_bounded_and_then_raises():
    f = make([FakeResponse(429)] * 5, max_attempts=5)
    with pytest.raises(FetchError) as excinfo:
        f.fetch("article-1")
    assert excinfo.value.attempts == 5
    assert excinfo.value.status == 429
    assert len(f.session.calls) == 5


def test_retry_after_header_is_honoured(no_sleeping):
    f = make([FakeResponse(429, **{"Retry-After": "7"}), FakeResponse(200)])
    f.fetch("article-1")
    assert 7.0 in no_sleeping


def test_retry_after_is_capped(no_sleeping):
    f = make(
        [FakeResponse(429, **{"Retry-After": "99999"}), FakeResponse(200)],
        retry_after_cap=60.0,
    )
    f.fetch("article-1")
    assert 60.0 in no_sleeping


def test_malformed_retry_after_falls_back_to_backoff(no_sleeping):
    f = make([FakeResponse(429, **{"Retry-After": "soon"}), FakeResponse(200)])
    assert f.fetch("article-1").attempts == 2


def test_backoff_grows_exponentially_and_is_capped(no_sleeping):
    f = make([FakeResponse(503)] * 5, max_attempts=5, backoff_base=2.0,
             backoff_cap=8.0)
    with pytest.raises(FetchError):
        f.fetch("article-1")
    assert no_sleeping == [2.0, 4.0, 8.0, 8.0]


def test_url_construction():
    f = make([])
    assert f.url_for("annex-3").endswith("/en/ai-act/annex-3")
