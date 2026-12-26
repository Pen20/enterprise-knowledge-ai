#!/usr/bin/env python3
"""Acquire official EU AI Act reference documents from EUR-Lex.

Dry run by default: without ``--execute`` nothing is requested or written.

Only URLs supplied explicitly with ``--url`` are fetched. There is no
discovery, crawling or hard-coded source list, and no legal source version
is assumed; the manifest records the version as not established.

Behaviour
---------
* Accepts only ``https`` URLs whose host is exactly ``eur-lex.europa.eu``.
  Every redirect target is validated before it is requested.
* Requests start at least ``--min-interval`` seconds apart (floor 3.0),
  counting retries and redirect hops.
* Transient failures (429, 5xx, network errors) are retried up to
  ``--max-attempts`` times. A server ``Retry-After`` is never undercut. If it
  exceeds ``--max-retry-after`` the URL is deferred and the run stops before
  any further request. Every HTTP attempt and retry decision is recorded.
* Response bodies are stored exactly as transferred: no decompression,
  no re-encoding, no normalisation. The SHA-256 is computed over those bytes.
* PDF structure is checked with PyMuPDF and XML well-formedness with lxml
  (external entities and network access disabled). Failing documents are
  quarantined.
* Files are created exclusively (hard-link commit) and never overwritten.
  A URL whose target already exists is re-verified against its provenance
  record (SHA-256, size, URL, status) and is only counted as a success if the
  check passes. Quarantined or unverifiable files are never counted as success.
* Evidence is persisted during the run: each execute run appends to an
  ``acquisition_journal_<UTC>.jsonl`` (fsync per event), writes one provenance
  record per document under ``provenance/``, and finally one new
  ``acquisition_manifest_<UTC>.json``. Existing manifests and journals are
  never overwritten. Orphaned partial files and documents without provenance
  are reported at run start and are neither accepted nor deleted.
* Transport success, technical validity and legal source verification are
  recorded as three separate fields. Legal verification is never performed.

Examples
--------
Dry run (no network, no writes)::

    .venv/bin/python scripts/acquire_eu_ai_act_reference.py --url <EUR-LEX URL>

Acquire::

    .venv/bin/python scripts/acquire_eu_ai_act_reference.py --url <EUR-LEX URL> --execute

Exit codes: 0 all URLs acquired or verified as present, 1 at least one URL was
not a success (or the run was halted), 2 bad invocation (including dry-run
validation failure).
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from lxml import etree
from urllib3.exceptions import HTTPError as Urllib3HTTPError

ALLOWED_HOST = "eur-lex.europa.eu"
MIN_INTERVAL_FLOOR = 3.0
MIN_INTERVAL_CEILING = 3600.0
USER_AGENT = "EnterpriseKnowledgeAI-ReferenceAcquisition/0.1"

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "data" / "raw" / "eu_ai_act_reference"
QUARANTINE_DIR = "quarantine"
PROVENANCE_DIR = "provenance"
TOOL_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

CONNECT_TIMEOUT = 15.0
BACKOFF_BASE = 5.0
BACKOFF_CAP = 60.0
SNIFF_BYTES = 64 * 1024
CHUNK_BYTES = 64 * 1024

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
#: Outcomes that count as a successful, verified acquisition for exit status.
SUCCESS_OUTCOMES = frozenset({"acquired", "skipped_existing"})

#: Media types accepted as reference documents, mapped to file extensions.
ACCEPTED_TYPES = {
    "application/pdf": ".pdf",
    "application/xml": ".xml",
    "text/xml": ".xml",
}
#: Media types that are only accepted when ``--allow-html`` is given.
HTML_TYPES = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
}

#: Phrases typical of CDN challenge pages and error pages. Heuristic only.
CHALLENGE_MARKERS = (
    "just a moment",
    "cf-chl",
    "challenge-platform",
    "captcha",
    "access denied",
    "request unsuccessful",
    "enable javascript and cookies",
    "<title>error",
    "<title>404",
    "<title>403",
    "<title>503",
)
HTML_START = re.compile(r"\s*(<!doctype\s+html|<html)")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
RETRY_AFTER_SECONDS_RE = re.compile(r"[0-9]+(\.[0-9]+)?")
DOCUMENT_NAME_RE = re.compile(r"[A-Za-z0-9_-]+-[0-9a-f]{8}\.(pdf|xml|html|bin)")

LIMITATIONS = [
    "legal_source_version is not determined by this script and is recorded as null.",
    "legal_source_verification is 'not_performed': a technically valid document is not verified as the legal source text.",
    "A successful HTTP 200 with a valid media type does not prove the document is the intended one.",
    "Technical validation checks PDF page structure (PyMuPDF) and XML well-formedness (lxml) only.",
    "Challenge and error detection is heuristic; it can miss novel pages and can match marker phrases in legal text.",
    "Only explicitly supplied URLs are fetched; the script does not discover or crawl documents.",
    "Stored bytes are the transferred bytes; non-identity Content-Encoding is quarantined.",
    "An interrupted execute run writes no manifest; its acquisition_journal_<UTC>.jsonl keeps the evidence written so far.",
    "Orphaned partial files and documents without provenance are reported at run start, never accepted and never deleted.",
    "Offline unit tests cover the logic; no live EUR-Lex acquisition has been run from this code.",
]


class AcquisitionError(RuntimeError):
    """A URL could not be acquired. The message is recorded in the manifest."""


class DeferredError(AcquisitionError):
    """The server asked for a wait longer than the budget; the run must stop."""


@dataclass(frozen=True)
class Policy:
    min_interval: float
    max_attempts: int
    read_timeout: float
    max_redirects: int
    max_bytes: int
    max_retry_after: float


def _monotonic() -> float:
    return time.monotonic()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def _sleep_at_least(seconds: float) -> None:
    """Sleep for at least ``seconds`` (guards against early wake-ups)."""
    if seconds <= 0:
        return
    deadline = _monotonic() + seconds
    while True:
        remaining = deadline - _monotonic()
        if remaining <= 0:
            return
        _sleep(remaining)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Throttle:
    """Enforces a minimum interval between the starts of consecutive requests."""

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._last_start: float | None = None

    def wait(self) -> None:
        if self._last_start is not None:
            remaining = self._interval - (_monotonic() - self._last_start)
            if remaining > 0:
                _sleep_at_least(remaining)
        self._last_start = _monotonic()


class Journal:
    """Append-only JSON-lines evidence log for one execute run, fsync'd per event."""

    def __init__(self, handle, name: str) -> None:
        self._handle = handle
        self.name = name

    @classmethod
    def create(cls, out_dir: Path, stamp: str) -> Journal:
        name = f"acquisition_journal_{stamp}.jsonl"
        return cls((out_dir / name).open("xb"), name)

    def append(self, event: dict) -> None:
        line = json.dumps({"at": _utc_now_iso(), **event}, sort_keys=True, ensure_ascii=True)
        self._handle.write((line + "\n").encode("utf-8"))
        self._handle.flush()
        os.fsync(self._handle.fileno())

    def close(self) -> None:
        self._handle.close()


def _journal_event(journal: Journal | None, event: dict) -> None:
    if journal is not None:
        journal.append(event)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def validate_url(url: str) -> str:
    """Return ``url`` if it is an https EUR-Lex URL with a document path.

    Raises ``ValueError`` otherwise.
    """
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise ValueError(f"scheme must be https: {url}")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"credentials in URL are not allowed: {url}")
    if parts.hostname != ALLOWED_HOST:
        raise ValueError(f"host {parts.hostname!r} is not {ALLOWED_HOST}: {url}")
    if parts.port not in (None, 443):
        raise ValueError(f"non-default port is not allowed: {url}")
    if parts.path in ("", "/"):
        raise ValueError(f"URL has no document path: {url}")
    return url


def parse_retry_after(raw: str | None, now: datetime) -> float | None:
    """Parse a Retry-After header (delta-seconds or HTTP-date) into seconds.

    Returns ``None`` when the header is absent or unparseable. A value too large
    to represent is clamped to the largest float, so it always exceeds any budget.
    """
    if not raw:
        return None
    value = raw.strip()
    if RETRY_AFTER_SECONDS_RE.fullmatch(value):
        seconds = float(value)
        if not math.isfinite(seconds):
            seconds = sys.float_info.max
        return seconds
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - now).total_seconds())


def _backoff_delay(attempt: int) -> float:
    return min(BACKOFF_BASE * (2 ** (attempt - 1)), BACKOFF_CAP)


def _note_attempt(
    record: dict, journal: Journal | None, url: str, attempt: int, started_at: str, **details
) -> None:
    entry = {"attempt": attempt, "started_at": started_at, **details}
    record["attempt_log"].append(entry)
    _journal_event(journal, {"event": "attempt", "url": url, **entry})


def _get_with_retries(
    session: requests.Session,
    throttle: Throttle,
    policy: Policy,
    url: str,
    record: dict,
    journal: Journal | None = None,
) -> requests.Response:
    """GET one URL (no redirects followed), retrying transient failures.

    Raises ``DeferredError`` if the server's Retry-After exceeds the budget.
    """
    last_error = "no attempt made"
    for attempt in range(1, policy.max_attempts + 1):
        throttle.wait()
        record["attempts"] += 1
        started_at = _utc_now_iso()
        final_attempt = attempt == policy.max_attempts
        try:
            response = session.get(
                url,
                allow_redirects=False,
                stream=True,
                timeout=(CONNECT_TIMEOUT, policy.read_timeout),
            )
        except requests.RequestException as exc:
            last_error = f"network error: {type(exc).__name__}"
            _log(f"  attempt {attempt}/{policy.max_attempts}: {last_error}")
            if final_attempt:
                _note_attempt(record, journal, url, attempt, started_at,
                              error=last_error, decision="give_up")
                break
            delay = _backoff_delay(attempt)
            _note_attempt(record, journal, url, attempt, started_at,
                          error=last_error, decision="retry_backoff", delay_seconds=delay)
            _sleep_at_least(delay)
            continue

        status = response.status_code
        raw_retry_after = response.headers.get("Retry-After")
        if status not in RETRYABLE_STATUS:
            _note_attempt(record, journal, url, attempt, started_at,
                          status=status, retry_after_header=raw_retry_after,
                          decision="return")
            return response
        if final_attempt:
            hint = parse_retry_after(raw_retry_after, datetime.now(UTC))
            if hint is not None and hint > 0:
                response.close()
                _note_attempt(record, journal, url, attempt, started_at,
                              status=status, retry_after_header=raw_retry_after,
                              retry_after_seconds=hint, decision="defer_retry_after_exhausted")
                raise DeferredError(f"Retry-After {hint:.0f}s on final attempt: {url}")
            _note_attempt(record, journal, url, attempt, started_at,
                          status=status, retry_after_header=raw_retry_after,
                          decision="return_retryable_status_exhausted")
            return response

        hint = parse_retry_after(raw_retry_after, datetime.now(UTC))
        response.close()
        last_error = f"HTTP {status}"
        if hint is None:
            delay = _backoff_delay(attempt)
            decision = "retry_backoff"
        elif hint > policy.max_retry_after:
            _note_attempt(record, journal, url, attempt, started_at,
                          status=status, retry_after_header=raw_retry_after,
                          retry_after_seconds=hint,
                          decision="defer_retry_after_over_budget")
            raise DeferredError(
                f"Retry-After {hint:.0f}s after HTTP {status} exceeds the "
                f"{policy.max_retry_after:.0f}s budget: {url}"
            )
        else:
            delay = hint
            decision = "retry_after"
        _note_attempt(record, journal, url, attempt, started_at,
                      status=status, retry_after_header=raw_retry_after,
                      retry_after_seconds=hint, decision=decision, delay_seconds=delay)
        _log(f"  attempt {attempt}/{policy.max_attempts}: {last_error}; waiting {delay:.1f}s")
        _sleep_at_least(delay)
    raise AcquisitionError(
        f"exhausted {policy.max_attempts} attempts for {url}: {last_error}"
    )


def _follow_redirects(
    session: requests.Session,
    throttle: Throttle,
    policy: Policy,
    url: str,
    record: dict,
    journal: Journal | None = None,
) -> tuple[requests.Response, str]:
    """Follow redirects manually, validating every hop before requesting it."""
    current = url
    for _ in range(policy.max_redirects + 1):
        validate_url(current)
        response = _get_with_retries(session, throttle, policy, current, record, journal)
        if response.status_code not in REDIRECT_STATUS:
            return response, current
        status = response.status_code
        location = response.headers.get("Location")
        response.close()
        if not location:
            raise AcquisitionError(f"HTTP {status} without Location at {current}")
        target = urljoin(current, location)
        try:
            validate_url(target)
        except ValueError as exc:
            raise AcquisitionError(f"redirect refused: {exc}") from exc
        record["redirect_chain"].append(
            {"from": current, "status": status, "to": target}
        )
        _log(f"  redirect {status}: {current} -> {target}")
        current = target
    raise AcquisitionError(f"more than {policy.max_redirects} redirects from {url}")


def _spool_body(
    response: requests.Response, tmp_path: Path, max_bytes: int
) -> tuple[str, int, bytes]:
    """Stream the body to ``tmp_path`` unchanged. Return (sha256, size, sniff)."""
    digest = hashlib.sha256()
    size = 0
    sniff = bytearray()
    with tmp_path.open("wb") as handle:
        for chunk in response.raw.stream(CHUNK_BYTES, decode_content=False):
            size += len(chunk)
            if size > max_bytes:
                raise AcquisitionError(f"body exceeds max-bytes ({max_bytes})")
            handle.write(chunk)
            digest.update(chunk)
            if len(sniff) < SNIFF_BYTES:
                sniff.extend(chunk[: SNIFF_BYTES - len(sniff)])
        handle.flush()
        os.fsync(handle.fileno())
    return digest.hexdigest(), size, bytes(sniff)


def _classify(
    status: int, media_type: str, sniff: bytes, size: int, allow_html: bool
) -> tuple[str | None, str]:
    """Return (rejection reason or None if accepted, file extension)."""
    extension = ACCEPTED_TYPES.get(media_type) or HTML_TYPES.get(media_type) or ".bin"
    if status != 200:
        return f"http_status_{status}", extension
    if size == 0:
        return "empty_body", extension

    text = sniff.decode("utf-8", errors="replace").lower()
    if media_type in HTML_TYPES:
        if not allow_html:
            return "unexpected_html", extension
    elif media_type in ACCEPTED_TYPES:
        if HTML_START.match(text):
            return "unexpected_html", extension
    else:
        return "unexpected_content_type", extension

    if media_type == "application/pdf":
        if not sniff.startswith(b"%PDF-"):
            return "content_type_mismatch", extension
    else:
        hits = [marker for marker in CHALLENGE_MARKERS if marker in text]
        if hits:
            return "challenge_or_error_page:" + ",".join(hits), extension
    return None, extension


def _xml_parser() -> etree.XMLParser:
    # No DTD loading, no entity substitution and no network access.
    return etree.XMLParser(
        resolve_entities=False,
        load_dtd=False,
        no_network=True,
        dtd_validation=False,
        huge_tree=False,
    )


def _validate_pdf(path: Path) -> tuple[str, str]:
    try:
        import pymupdf
    except ImportError:
        return "invalid", "PDF validator unavailable (PyMuPDF not installed)"
    try:
        doc = pymupdf.open(str(path), filetype="pdf")
    except (RuntimeError, OSError, ValueError) as exc:
        return "invalid", f"unreadable PDF: {type(exc).__name__}"
    try:
        if doc.needs_pass:
            return "invalid", "encrypted PDF"
        pages = doc.page_count
    except (RuntimeError, OSError, ValueError) as exc:
        return "invalid", f"unreadable PDF: {type(exc).__name__}"
    finally:
        doc.close()
    if pages < 1:
        return "invalid", "PDF has no pages"
    return "valid", f"PDF with {pages} page(s)"


def _validate_xml(path: Path) -> tuple[str, str]:
    try:
        root = etree.parse(str(path), _xml_parser()).getroot()
    except (etree.LxmlError, OSError, ValueError) as exc:
        return "invalid", f"not well-formed XML: {type(exc).__name__}"
    if root is None:
        return "invalid", "XML has no root element"
    return "valid", f"well-formed XML, root <{etree.QName(root).localname}>"


def validate_structure(path: Path, media_type: str | None) -> tuple[str, str]:
    """Technical validity check. Returns (status, detail).

    ``status`` is ``valid``, ``invalid`` or ``not_applicable``. This says nothing
    about whether the document is the legal source text.
    """
    if media_type == "application/pdf":
        return _validate_pdf(path)
    if media_type in ("application/xml", "text/xml"):
        return _validate_xml(path)
    return "not_applicable", "no structural validator for this media type"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _commit_exclusive(source: Path, target: Path) -> bool:
    """Make ``target`` refer to ``source``'s bytes only if ``target`` is absent.

    Returns False if ``target`` already exists. Other OSErrors propagate.
    """
    try:
        os.link(source, target)
    except FileExistsError:
        return False
    return True


def _write_json_exclusive(final: Path, payload: dict) -> None:
    """Create ``final`` with JSON content. Never overwrites an existing file."""
    data = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=final.parent, prefix=f".{final.name}.", suffix=".partial"
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if not _commit_exclusive(tmp, final):
            raise AcquisitionError(f"already exists, not overwritten: {final}")
    finally:
        if tmp.exists():
            tmp.unlink()


def _target_stem(url: str) -> str:
    """Deterministic, filesystem-safe stem: readable part plus URL hash."""
    segments = [s for s in urlsplit(url).path.split("/") if s][-4:]
    readable = re.sub(r"[^A-Za-z0-9_-]+", "_", "_".join(segments)).strip("_")[:80]
    identity = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    return f"{readable or 'document'}-{identity}"


def _existing_matches(out_dir: Path, stem: str) -> list[Path]:
    matches = list(out_dir.glob(f"{stem}.*"))
    matches += list((out_dir / QUARANTINE_DIR).glob(f"{stem}.*"))
    return sorted(p for p in matches if p.is_file())


def _new_record(url: str) -> dict:
    return {
        "requested_url": url,
        "final_url": None,
        "redirect_chain": [],
        "attempts": 0,
        "attempt_log": [],
        "http_status": None,
        "retrieved_at": None,
        "content_type": None,
        "content_encoding": None,
        "content_length_header": None,
        "etag": None,
        "last_modified": None,
        "file_path": None,
        "file_size_bytes": None,
        "sha256": None,
        # Three separate questions, answered separately:
        "transport_status": "not_attempted",  # ok | failed | not_attempted
        "technical_validation": {"status": "not_run", "detail": None},
        "legal_source_verification": "not_performed",
        "provenance_file": None,
        "outcome": None,
        "reason": None,
        "warnings": [],
    }


def _verify_provenance(
    url: str, stem: str, out_dir: Path, document: Path, record: dict
) -> str | None:
    """Check an accepted existing file against its provenance record.

    Returns None when verified, otherwise the reason it cannot be trusted.
    """
    prov_path = out_dir / PROVENANCE_DIR / f"{stem}.json"
    if not prov_path.is_file():
        return "missing provenance record"
    try:
        meta = json.loads(prov_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return f"invalid provenance record: {type(exc).__name__}"
    if not isinstance(meta, dict):
        return "invalid provenance record: not an object"
    if meta.get("requested_url") != url:
        return "provenance requested_url does not match"
    if meta.get("status") != "accepted":
        return f"provenance status is {meta.get('status')!r}, not 'accepted'"
    if meta.get("file_path") != document.relative_to(out_dir).as_posix():
        return "provenance file_path does not match"
    recorded = meta.get("sha256")
    if not isinstance(recorded, str) or not SHA256_RE.fullmatch(recorded):
        return "provenance has no valid sha256"
    if meta.get("size_bytes") != document.stat().st_size:
        return "file size does not match provenance"
    actual = _sha256_file(document)
    if actual != recorded:
        return f"sha256 mismatch (recorded {recorded[:12]}, actual {actual[:12]})"
    final_url = meta.get("final_url")
    try:
        if not isinstance(final_url, str):
            raise TypeError("missing final URL")
        validate_url(final_url)
    except (TypeError, ValueError):
        return "invalid provenance final_url"
    if meta.get("http_status") != 200:
        return "invalid provenance http_status"
    try:
        retrieved = datetime.fromisoformat(meta["retrieved_at"])
        if retrieved.utcoffset() is None:
            raise ValueError("missing timezone")
    except (KeyError, TypeError, ValueError):
        return "invalid provenance retrieved_at"
    media = meta.get("media_type")
    if not isinstance(media, str) or media not in (ACCEPTED_TYPES | HTML_TYPES):
        return "invalid provenance media_type"
    if document.suffix != (ACCEPTED_TYPES | HTML_TYPES)[media]:
        return "provenance media_type does not match extension"
    if meta.get("content_encoding") not in (None, "", "identity"):
        return "unsupported provenance content_encoding"
    if meta.get("legal_source_verification") != "not_performed":
        return "invalid provenance legal_source_verification"
    status, detail = validate_structure(document, media)
    if status == "invalid":
        return f"technical validation failed: {detail}"

    record["sha256"] = actual
    record["file_size_bytes"] = document.stat().st_size
    record["final_url"] = meta.get("final_url")
    record["http_status"] = meta.get("http_status")
    record["retrieved_at"] = meta.get("retrieved_at")
    record["provenance_file"] = f"{PROVENANCE_DIR}/{stem}.json"
    record["technical_validation"] = {"status": status, "detail": detail}
    return None


def _verify_existing(
    url: str, stem: str, out_dir: Path, existing: list[Path], record: dict
) -> None:
    """Classify a URL whose target already exists. Never fetches, never overwrites."""
    record["file_path"] = str(existing[0].relative_to(out_dir))
    quarantine_dir = out_dir / QUARANTINE_DIR
    if any(path.parent == quarantine_dir for path in existing):
        record["outcome"] = "existing_quarantined"
        record["reason"] = (
            "quarantined document present; not an acquisition success; not overwritten"
        )
        return
    if len(existing) != 1:
        record["outcome"] = "existing_unverified"
        record["reason"] = f"{len(existing)} files share this target; not verified"
        return
    try:
        problem = _verify_provenance(url, stem, out_dir, existing[0], record)
    except OSError as exc:
        problem = f"existing file unreadable: {type(exc).__name__}"
    if problem is not None:
        record["outcome"] = "existing_unverified"
        record["reason"] = f"{problem}; not overwritten; not counted as success"
        return
    record["outcome"] = "skipped_existing"
    record["reason"] = "verified against recorded sha256 and provenance; not re-fetched"


def _write_provenance(
    out_dir: Path, stem: str, record: dict, media_type: str | None, status: str
) -> None:
    payload = {
        "schema_version": 1,
        "status": status,  # accepted | quarantined
        "requested_url": record["requested_url"],
        "final_url": record["final_url"],
        "redirect_chain": record["redirect_chain"],
        "file_path": record["file_path"],
        "size_bytes": record["file_size_bytes"],
        "sha256": record["sha256"],
        "media_type": media_type,
        "http_status": record["http_status"],
        "content_type": record["content_type"],
        "content_encoding": record["content_encoding"],
        "etag": record["etag"],
        "last_modified": record["last_modified"],
        "retrieved_at": record["retrieved_at"],
        "technical_validation": record["technical_validation"],
        "legal_source_verification": "not_performed",
        "tool_sha256": TOOL_SHA256,
    }
    prov_dir = out_dir / PROVENANCE_DIR
    prov_dir.mkdir(parents=True, exist_ok=True)
    _write_json_exclusive(prov_dir / f"{stem}.json", payload)
    record["provenance_file"] = f"{PROVENANCE_DIR}/{stem}.json"


def _fetch_new(
    url: str,
    session: requests.Session,
    throttle: Throttle,
    policy: Policy,
    out_dir: Path,
    allow_html: bool,
    stem: str,
    record: dict,
    journal: Journal | None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=out_dir, prefix=f".{stem}.", suffix=".partial")
    os.close(fd)
    tmp = Path(tmp_name)
    response: requests.Response | None = None
    try:
        response, final_url = _follow_redirects(
            session, throttle, policy, url, record, journal
        )
        headers = response.headers
        record["final_url"] = final_url
        record["http_status"] = response.status_code
        record["retrieved_at"] = _utc_now_iso()
        record["content_type"] = headers.get("Content-Type")
        record["content_encoding"] = headers.get("Content-Encoding")
        record["content_length_header"] = headers.get("Content-Length")
        record["etag"] = headers.get("ETag")
        record["last_modified"] = headers.get("Last-Modified")

        encoding = (headers.get("Content-Encoding") or "").strip().lower()
        if encoding not in ("", "identity"):
            record["warnings"].append(f"stored_bytes_are_content_encoded:{encoding}")

        digest, size, sniff = _spool_body(response, tmp, policy.max_bytes)
        response.close()
        response = None

        expected = (headers.get("Content-Length") or "").strip()
        if expected.isdigit() and int(expected) != size:
            raise AcquisitionError(
                f"truncated transfer: Content-Length {expected} but received {size}"
            )
        record["transport_status"] = "ok"

        media_type = (headers.get("Content-Type") or "").split(";")[0].strip().lower()
        reason, extension = _classify(
            response_status(record), media_type, sniff, size, allow_html
        )
        if encoding not in ("", "identity"):
            reason = f"unsupported_content_encoding:{encoding}"
        if reason is None:
            tech_status, tech_detail = validate_structure(tmp, media_type)
            record["technical_validation"] = {"status": tech_status, "detail": tech_detail}
            if tech_status == "invalid":
                reason = f"invalid_document: {tech_detail}"

        target_dir = out_dir if reason is None else out_dir / QUARANTINE_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{stem}{extension}"

        record["file_path"] = str(target.relative_to(out_dir))
        record["file_size_bytes"] = size
        record["sha256"] = digest

        if not _commit_exclusive(tmp, target):
            record["outcome"] = "refused_existing_target"
            record["reason"] = "target appeared during run; not overwritten"
            return
        record["outcome"] = "acquired" if reason is None else "rejected"
        record["reason"] = reason
        try:
            _write_provenance(
                out_dir, stem, record, media_type,
                "accepted" if reason is None else "quarantined",
            )
        except (AcquisitionError, OSError) as exc:
            # The document exists without provenance: it can never count as success.
            raise AcquisitionError(
                f"document committed but provenance not recorded: {exc}"
            ) from exc
    except DeferredError as exc:
        record["outcome"] = "deferred"
        record["reason"] = str(exc)
    except (
        AcquisitionError,
        ValueError,
        OSError,
        requests.RequestException,
        Urllib3HTTPError,
    ) as exc:
        record["outcome"] = "error"
        record["reason"] = str(exc)
    finally:
        if response is not None:
            response.close()
        if record["transport_status"] == "not_attempted" and record["outcome"] in (
            "deferred", "error"
        ):
            record["transport_status"] = "failed"
        if tmp.exists():
            tmp.unlink()


def acquire_one(
    url: str,
    session: requests.Session,
    throttle: Throttle,
    policy: Policy,
    out_dir: Path,
    allow_html: bool,
    journal: Journal | None = None,
) -> dict:
    """Acquire one URL and return its manifest record. Never raises for
    expected failures; they are recorded with an outcome other than success.
    """
    stem = _target_stem(url)
    record = _new_record(url)
    existing = _existing_matches(out_dir, stem)
    if existing:
        _verify_existing(url, stem, out_dir, existing, record)
    else:
        _fetch_new(url, session, throttle, policy, out_dir, allow_html, stem, record, journal)
    _journal_event(journal, {
        "event": "url_done",
        "url": url,
        "outcome": record["outcome"],
        "reason": record["reason"],
        "file_path": record["file_path"],
        "sha256": record["sha256"],
        "provenance_file": record["provenance_file"],
    })
    return record


def _not_attempted_record(url: str, reason: str) -> dict:
    record = _new_record(url)
    record["outcome"] = "not_attempted"
    record["reason"] = reason
    return record


def response_status(record: dict) -> int:
    return int(record["http_status"] or 0)


def _scan_orphans(out_dir: Path) -> list[dict]:
    """Report (never delete) partial files and unpaired documents or provenance."""
    found: list[dict] = []
    if not out_dir.is_dir():
        return found
    documents: dict[str, str] = {}
    for folder in (out_dir, out_dir / QUARANTINE_DIR):
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            if not path.is_file():
                continue
            relative = path.relative_to(out_dir).as_posix()
            if path.name.startswith(".") and path.name.endswith(".partial"):
                found.append({"path": relative, "kind": "partial_file"})
            elif DOCUMENT_NAME_RE.fullmatch(path.name):
                documents.setdefault(path.name.rsplit(".", 1)[0], relative)
    prov_dir = out_dir / PROVENANCE_DIR
    provenance = {p.stem for p in prov_dir.glob("*.json")} if prov_dir.is_dir() else set()
    for stem in sorted(set(documents) - provenance):
        found.append({"path": documents[stem], "kind": "document_without_provenance"})
    for stem in sorted(provenance - set(documents)):
        found.append({"path": f"{PROVENANCE_DIR}/{stem}.json", "kind": "provenance_without_document"})
    return found


def _write_manifest(out_dir: Path, stamp: str, manifest: dict) -> Path:
    final = out_dir / f"acquisition_manifest_{stamp}.json"
    _write_json_exclusive(final, manifest)
    return final


def _min_interval(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {value}") from exc
    if not (MIN_INTERVAL_FLOOR <= number <= MIN_INTERVAL_CEILING):
        raise argparse.ArgumentTypeError(
            f"must be between {MIN_INTERVAL_FLOOR} and {MIN_INTERVAL_CEILING}"
        )
    return number


def _bounded_float(low: float, high: float):
    def parse(value: str) -> float:
        try:
            number = float(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"not a number: {value}") from exc
        if not math.isfinite(number):
            raise argparse.ArgumentTypeError(f"must be finite: {value}")
        if not (low <= number <= high):
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number

    return parse


def _bounded_int(low: int, high: int):
    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"not an integer: {value}") from exc
        if not (low <= number <= high):
            raise argparse.ArgumentTypeError(f"must be between {low} and {high}")
        return number

    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="acquire_eu_ai_act_reference",
        description="Acquire explicitly supplied official EUR-Lex EU AI Act "
        "reference documents. Dry run unless --execute is given.",
    )
    parser.add_argument(
        "--url",
        action="append",
        required=True,
        metavar="URL",
        help="Explicit https://eur-lex.europa.eu/ document URL. Repeatable.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform network requests and write files. Without it, dry run.",
    )
    parser.add_argument(
        "--allow-html",
        action="store_true",
        help="Accept HTML responses (still checked for error and challenge pages).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Destination directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--min-interval",
        type=_min_interval,
        default=MIN_INTERVAL_FLOOR,
        help=f"Seconds between requests, at least {MIN_INTERVAL_FLOOR} (default: 3.0).",
    )
    parser.add_argument(
        "--max-attempts",
        type=_bounded_int(1, 5),
        default=3,
        help="Attempts per request, 1-5 (default: 3).",
    )
    parser.add_argument(
        "--max-redirects",
        type=_bounded_int(0, 5),
        default=3,
        help="Redirect hops followed, 0-5 (default: 3).",
    )
    parser.add_argument(
        "--read-timeout",
        type=_bounded_float(1.0, 600.0),
        default=60.0,
        help="Read timeout in seconds, finite, 1-600 (default: 60).",
    )
    parser.add_argument(
        "--max-bytes",
        type=_bounded_int(1, 512 * 1024 * 1024),
        default=50 * 1024 * 1024,
        help="Maximum body size in bytes (default: 52428800).",
    )
    parser.add_argument(
        "--max-retry-after",
        type=_bounded_float(0.0, 3600.0),
        default=120.0,
        help="Waiting budget in seconds for a server Retry-After, finite, 0-3600 "
        "(default: 120). A longer Retry-After defers the run instead of waiting.",
    )
    return parser


def _validated_urls(raw_urls: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for url in raw_urls:
        validate_url(url)
        if url in seen:
            raise ValueError(f"duplicate --url: {url}")
        seen.add(url)
        result.append(url)
    return result


def _policy_dict(policy: Policy) -> dict:
    return {
        "min_interval_seconds": policy.min_interval,
        "max_attempts": policy.max_attempts,
        "max_redirects": policy.max_redirects,
        "read_timeout_seconds": policy.read_timeout,
        "connect_timeout_seconds": CONNECT_TIMEOUT,
        "max_bytes": policy.max_bytes,
        "max_retry_after_seconds": policy.max_retry_after,
    }


def _dry_run_report(urls: list[str], out_dir: Path, policy: Policy, allow_html: bool) -> dict:
    entries = []
    for url in urls:
        existing = _existing_matches(out_dir, _target_stem(url))
        entries.append(
            {
                "requested_url": url,
                "target_stem": _target_stem(url),
                "already_present": [str(p.relative_to(out_dir)) for p in existing],
                "would_fetch": not existing,
            }
        )
    return {
        "mode": "dry-run",
        "network_requests_made": 0,
        "files_written": 0,
        "output_dir": str(out_dir),
        "allowed_host": ALLOWED_HOST,
        "allow_html": allow_html,
        "policy": _policy_dict(policy),
        "entries": entries,
    }


def _make_session(allow_html: bool) -> requests.Session:
    session = requests.Session()
    accept = "application/pdf, application/xml, text/xml"
    if allow_html:
        accept += ", text/html, application/xhtml+xml"
    session.headers.update(
        {
            "User-Agent": USER_AGENT,
            "Accept": accept,
            # Keep stored bytes identical to the transferred representation.
            "Accept-Encoding": "identity",
        }
    )
    return session


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        urls = _validated_urls(args.url)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    policy = Policy(
        min_interval=args.min_interval,
        max_attempts=args.max_attempts,
        read_timeout=args.read_timeout,
        max_redirects=args.max_redirects,
        max_bytes=args.max_bytes,
        max_retry_after=args.max_retry_after,
    )
    out_dir: Path = args.output_dir

    if not args.execute:
        report = _dry_run_report(urls, out_dir, policy, args.allow_html)
        print(json.dumps(report, indent=2, sort_keys=True))
        print(
            "DRY RUN: no requests made and no files written. "
            "Add --execute to acquire.",
            file=sys.stderr,
        )
        return 0

    started = datetime.now(UTC)
    stamp = started.strftime("%Y%m%dT%H%M%S%fZ")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        journal = Journal.create(out_dir, stamp)
    except OSError as exc:
        print(f"error: cannot open run journal: {exc}", file=sys.stderr)
        return 1

    orphans = _scan_orphans(out_dir)
    entries: list[dict] = []
    halted: str | None = None
    session: requests.Session | None = None
    try:
        session = _make_session(args.allow_html)
        throttle = Throttle(policy.min_interval)
        journal.append({
            "event": "run_started",
            "urls": urls,
            "policy": _policy_dict(policy),
            "allow_html": args.allow_html,
            "tool_sha256": TOOL_SHA256,
        })
        if orphans:
            journal.append({"event": "orphans_found", "orphans": orphans})
        for index, url in enumerate(urls, start=1):
            if halted is not None:
                entries.append(_not_attempted_record(url, halted))
                continue
            _log(f"[{index}/{len(urls)}] {url}")
            entry = acquire_one(
                url, session, throttle, policy, out_dir, args.allow_html, journal
            )
            entries.append(entry)
            if entry["outcome"] == "deferred":
                halted = f"not attempted: run halted after deferral ({entry['reason']})"
        counts: dict[str, int] = {}
        for entry in entries:
            counts[entry["outcome"]] = counts.get(entry["outcome"], 0) + 1
        journal.append({"event": "run_finished", "outcomes": counts})
    finally:
        if session is not None:
            session.close()
        journal.close()

    manifest = {
        "schema_version": 2,
        "tool": "scripts/acquire_eu_ai_act_reference.py",
        "tool_sha256": TOOL_SHA256,
        "run_stamp": stamp,
        "run_started_at": started.isoformat(timespec="seconds"),
        "run_finished_at": _utc_now_iso(),
        "allowed_host": ALLOWED_HOST,
        "allow_html": args.allow_html,
        "policy": _policy_dict(policy),
        "journal_file": journal.name,
        "orphans_at_start": orphans,
        "legal_source_version": None,
        "legal_source_version_status": "not_established",
        "legal_source_verification": "not_performed",
        "limitations": LIMITATIONS,
        "summary": {"requested": len(urls), "outcomes": counts},
        "entries": entries,
    }
    try:
        manifest_path = _write_manifest(out_dir, stamp, manifest)
    except (AcquisitionError, OSError) as exc:
        print(f"error: cannot write manifest: {exc}", file=sys.stderr)
        return 1

    print(f"Manifest: {manifest_path}")
    print(f"Journal: {out_dir / journal.name}")
    for outcome, count in sorted(counts.items()):
        print(f"  {outcome}: {count}")

    return 0 if all(entry["outcome"] in SUCCESS_OUTCOMES for entry in entries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
