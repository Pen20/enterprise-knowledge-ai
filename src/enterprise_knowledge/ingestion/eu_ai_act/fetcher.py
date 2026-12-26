"""Polite HTTP retrieval for the AI Act Explorer.

The Explorer sits behind CloudFront, which burst-limits with HTTP 429 even at
modest request rates. Observed behaviour: a 429 arrives with no Retry-After
header and the same URL succeeds moments later, so 429 is treated as transient
and retried with exponential backoff rather than as a hard quota.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

import requests

BASE_URL = "https://ai-act-service-desk.ec.europa.eu/en/ai-act"
USER_AGENT = "EnterpriseKnowledgeAI/0.1 (research ingestion; contact via repo)"

#: Status codes worth retrying: burst limiting and transient gateway errors.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class FetchError(RuntimeError):
    """Raised when a URL could not be retrieved within the retry budget."""

    def __init__(
        self, message: str, *, status: int | None, attempts: int
    ) -> None:
        super().__init__(message)
        self.status = status
        self.attempts = attempts


@dataclass(slots=True)
class FetchResult:
    content: bytes
    status: int
    etag: str | None
    last_modified: str | None
    attempts: int


@dataclass(slots=True)
class FetchPolicy:
    """Rate-limiting and retry policy.

    Defaults are deliberately conservative: this is a public institutional
    website and the whole corpus is only 313 requests.
    """

    min_interval: float = 1.5
    jitter: float = 0.4
    max_attempts: int = 5
    backoff_base: float = 2.0
    backoff_cap: float = 32.0
    timeout: float = 30.0
    #: Upper bound honoured for a server-provided Retry-After.
    retry_after_cap: float = 60.0


@dataclass(slots=True)
class Fetcher:
    """Sequential fetcher enforcing a minimum interval between requests."""

    policy: FetchPolicy = field(default_factory=FetchPolicy)
    session: requests.Session | None = None
    _last_request: float = field(default=0.0, init=False)

    def __post_init__(self) -> None:
        if self.session is None:
            self.session = requests.Session()
            self.session.headers.update({"User-Agent": USER_AGENT})

    def url_for(self, slug: str) -> str:
        return f"{BASE_URL}/{slug}"

    def _throttle(self) -> None:
        if self._last_request == 0.0:
            return
        elapsed = time.monotonic() - self._last_request
        wait = self.policy.min_interval - elapsed
        if wait > 0:
            time.sleep(wait + random.uniform(0.0, self.policy.jitter))

    def _retry_after(self, response: requests.Response) -> float | None:
        raw = response.headers.get("Retry-After")
        if not raw:
            return None
        try:
            return min(float(raw), self.policy.retry_after_cap)
        except ValueError:
            return None

    def fetch(self, slug: str) -> FetchResult:
        """Retrieve one provision page, retrying transient failures.

        Raises :class:`FetchError` when the retry budget is exhausted.
        """
        url = self.url_for(slug)
        last_status: int | None = None
        last_error: str = "unknown error"

        assert self.session is not None

        for attempt in range(1, self.policy.max_attempts + 1):
            self._throttle()
            try:
                response = self.session.get(url, timeout=self.policy.timeout)
                self._last_request = time.monotonic()
            except requests.RequestException as exc:
                last_error = f"{type(exc).__name__}: {exc}"
                last_status = None
            else:
                last_status = response.status_code
                if response.status_code == 200:
                    return FetchResult(
                        content=response.content,
                        status=response.status_code,
                        etag=response.headers.get("ETag"),
                        last_modified=response.headers.get("Last-Modified"),
                        attempts=attempt,
                    )
                last_error = f"HTTP {response.status_code}"
                if response.status_code not in RETRYABLE_STATUS:
                    raise FetchError(
                        f"Non-retryable {last_error} for {url}",
                        status=last_status,
                        attempts=attempt,
                    )
                hinted = self._retry_after(response)
                if hinted is not None:
                    time.sleep(hinted)
                    continue

            if attempt < self.policy.max_attempts:
                delay = min(
                    self.policy.backoff_base * (2 ** (attempt - 1)),
                    self.policy.backoff_cap,
                )
                time.sleep(delay + random.uniform(0.0, self.policy.jitter))

        raise FetchError(
            f"Exhausted {self.policy.max_attempts} attempts for {url}: "
            f"{last_error}",
            status=last_status,
            attempts=self.policy.max_attempts,
        )
