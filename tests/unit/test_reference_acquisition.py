"""Offline tests for scripts/acquire_eu_ai_act_reference.py.

Every HTTP exchange is mocked. An autouse guard fails any test that opens a
socket or resolves a host, and time is faked so retry and rate-limit tests
never sleep. Nothing here touches the real data or report directories.
"""

from __future__ import annotations

import email.utils
import gzip
import hashlib
import importlib.util
import itertools
import json
import os
import socket
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pymupdf
import pytest
import requests
from lxml import etree
from requests.structures import CaseInsensitiveDict

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "acquire_eu_ai_act_reference.py"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "acquire_eu_ai_act_reference", SCRIPT_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


acq = _load_module()

URL_XML = "https://eur-lex.europa.eu/legal-content/EN/TXT/XML/?uri=CELEX:32024R1689"
URL_OTHER = "https://eur-lex.europa.eu/legal-content/EN/TXT/XML/?uri=CELEX:32024R0001"
URL_PDF = "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32024R1689"
VALID_XML = b'<?xml version="1.0" encoding="UTF-8"?>\n<act><article n="1">Text</article></act>\n'
CHALLENGE_XML = b'<?xml version="1.0"?><page>Just a moment... cf-chl</page>'


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeRaw:
    def __init__(self, body: bytes, chunk: int = 7) -> None:
        self._body = body
        self._chunk = chunk

    def stream(self, amt, decode_content=False):
        for start in range(0, len(self._body), self._chunk):
            yield self._body[start : start + self._chunk]


class FakeResponse:
    def __init__(self, status: int = 200, headers=None, body: bytes = b"") -> None:
        self.status_code = status
        self.headers = CaseInsensitiveDict(headers or {})
        self.raw = FakeRaw(body)
        self.closed = False

    def close(self) -> None:
        self.closed = True


def ok(body: bytes, content_type: str = "application/xml", headers=None) -> FakeResponse:
    head = {"Content-Type": content_type, "Content-Length": str(len(body))}
    head.update(headers or {})
    return FakeResponse(200, head, body)


class FakeSession:
    """Serves queued responses per URL. Queue items may be exceptions to raise."""

    def __init__(self, routes, clock: FakeClock | None = None) -> None:
        self.routes = {url: list(items) for url, items in routes.items()}
        self.calls: list[str] = []
        self.call_times: list[float] = []
        self.responses: list[FakeResponse] = []
        self.clock = clock
        self.closed = False

    def get(self, url, **kwargs):
        self.calls.append(url)
        self.call_times.append(self.clock.now if self.clock else 0.0)
        queue = self.routes.get(url)
        if not queue:
            raise AssertionError(f"unexpected request in offline test: {url}")
        item = queue.pop(0)
        if isinstance(item, BaseException):
            raise item
        self.responses.append(item)
        return item

    def close(self) -> None:
        self.closed = True


# --------------------------------------------------------------------------
# Fixtures and helpers
# --------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access attempted by an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def clock(monkeypatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr(acq, "_monotonic", fake.monotonic)
    monkeypatch.setattr(acq, "_sleep", fake.sleep)
    return fake


@pytest.fixture
def use_session(monkeypatch, clock):
    def install(routes, session_clock=None) -> FakeSession:
        session = FakeSession(routes, session_clock or clock)
        monkeypatch.setattr(acq, "_make_session", lambda allow_html: session)
        return session

    return install


def make_policy(**overrides):
    values = {
        "min_interval": 3.0,
        "max_attempts": 3,
        "read_timeout": 60.0,
        "max_redirects": 3,
        "max_bytes": 1024 * 1024,
        "max_retry_after": 120.0,
    }
    values.update(overrides)
    return acq.Policy(**values)


def fetch(out_dir: Path, url: str, session, allow_html: bool = False, **policy_overrides):
    return acq.acquire_one(
        url, session, acq.Throttle(3.0), make_policy(**policy_overrides),
        out_dir, allow_html,
    )


def run_main(out_dir: Path, *urls: str, extra=()) -> int:
    argv: list[str] = []
    for url in urls:
        argv += ["--url", url]
    argv += ["--execute", "--output-dir", str(out_dir), *extra]
    return acq.main(argv)


def manifests(out_dir: Path) -> list[Path]:
    return sorted(out_dir.glob("acquisition_manifest_*.json"))


def load_manifest(out_dir: Path) -> dict:
    paths = manifests(out_dir)
    assert paths, "no manifest was written"
    return json.loads(paths[-1].read_text(encoding="utf-8"))


def make_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    try:
        doc.new_page()
        return doc.tobytes()
    finally:
        doc.close()


def stem_of(url: str) -> str:
    return acq._target_stem(url)


def acquire_valid(out_dir: Path, clock: FakeClock) -> dict:
    session = FakeSession({URL_XML: [ok(VALID_XML)]}, clock)
    record = fetch(out_dir, URL_XML, session)
    assert record["outcome"] == "acquired", record["reason"]
    return record


# --------------------------------------------------------------------------
# URL validation and redirects
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://eur-lex.europa.eu/legal-content/x",
        "https://example.com/legal-content/x",
        "https://eur-lex.europa.eu.evil.example/legal-content/x",
        "https://user:pw@eur-lex.europa.eu/legal-content/x",
        "https://eur-lex.europa.eu:8443/legal-content/x",
        "https://eur-lex.europa.eu/",
        "https://eur-lex.europa.eu",
    ],
)
def test_forbidden_urls_are_rejected(url):
    with pytest.raises(ValueError):
        acq.validate_url(url)


def test_allowed_url_is_accepted_and_duplicates_rejected():
    assert acq.validate_url(URL_XML) == URL_XML
    with pytest.raises(ValueError, match="duplicate"):
        acq._validated_urls([URL_XML, URL_XML])


def test_redirect_to_foreign_host_is_refused_before_request(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(302, {"Location": "https://evil.example/x"})]}, clock
    )
    record = acq._new_record(URL_XML)
    with pytest.raises(acq.AcquisitionError, match="redirect refused"):
        acq._follow_redirects(session, acq.Throttle(3.0), make_policy(), URL_XML, record)
    assert session.calls == [URL_XML]


def test_redirect_downgrade_to_http_is_refused(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(301, {"Location": "http://eur-lex.europa.eu/x"})]}, clock
    )
    with pytest.raises(acq.AcquisitionError, match="redirect refused"):
        acq._follow_redirects(
            session, acq.Throttle(3.0), make_policy(), URL_XML, acq._new_record(URL_XML)
        )
    assert session.calls == [URL_XML]


def test_allowed_redirect_is_followed_and_recorded(clock):
    session = FakeSession(
        {
            URL_OTHER: [FakeResponse(302, {"Location": URL_XML})],
            URL_XML: [ok(VALID_XML)],
        },
        clock,
    )
    record = acq._new_record(URL_OTHER)
    response, final = acq._follow_redirects(
        session, acq.Throttle(3.0), make_policy(), URL_OTHER, record
    )
    assert final == URL_XML
    assert response.status_code == 200
    assert record["redirect_chain"] == [{"from": URL_OTHER, "status": 302, "to": URL_XML}]


def test_redirect_limit_is_enforced(clock):
    session = FakeSession({URL_XML: [FakeResponse(302, {"Location": URL_OTHER})]}, clock)
    with pytest.raises(acq.AcquisitionError, match="more than 0 redirects"):
        acq._follow_redirects(
            session, acq.Throttle(3.0), make_policy(max_redirects=0), URL_XML,
            acq._new_record(URL_XML),
        )


# --------------------------------------------------------------------------
# Dry run
# --------------------------------------------------------------------------


def test_dry_run_makes_no_requests_and_writes_nothing(tmp_path, monkeypatch, capsys):
    def no_session(allow_html):
        raise AssertionError("dry run must not create an HTTP session")

    monkeypatch.setattr(acq, "_make_session", no_session)
    out = tmp_path / "out"
    assert acq.main(["--url", URL_XML, "--output-dir", str(out)]) == 0
    assert not out.exists()
    assert list(tmp_path.iterdir()) == []
    report = json.loads(capsys.readouterr().out)
    assert report["network_requests_made"] == 0
    assert report["files_written"] == 0
    assert report["entries"][0]["would_fetch"] is True


# --------------------------------------------------------------------------
# Retry-After parsing and waiting budget
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("120", 120.0),
        ("1.5", 1.5),
        (" 7 ", 7.0),
        ("0", 0.0),
        ("-1", None),
        ("soon", None),
        ("1e3", None),
        ("", None),
        (None, None),
    ],
)
def test_retry_after_delta_seconds_parsing(raw, expected):
    assert acq.parse_retry_after(raw, datetime.now(UTC)) == expected


def test_retry_after_http_date_is_relative_to_now():
    now = datetime(2026, 11, 25, 12, 0, 0, tzinfo=UTC)
    future = email.utils.format_datetime(now + timedelta(seconds=90), usegmt=True)
    past = email.utils.format_datetime(now - timedelta(seconds=90), usegmt=True)
    assert acq.parse_retry_after(future, now) == 90.0
    assert acq.parse_retry_after(past, now) == 0.0


def test_retry_after_http_date_without_zone_is_utc():
    now = datetime(2026, 11, 25, 12, 0, 0, tzinfo=UTC)
    assert acq.parse_retry_after("25 Nov 2026 12:01:00", now) == 60.0


def test_absurd_retry_after_is_clamped_to_finite_value():
    value = acq.parse_retry_after("9" * 400, datetime.now(UTC))
    assert value == sys.float_info.max


def test_retry_after_is_never_undercut(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(503, {"Retry-After": "10"}), ok(VALID_XML)]}, clock
    )
    record = acq._new_record(URL_XML)
    response = acq._get_with_retries(session, acq.Throttle(3.0), make_policy(), URL_XML, record)
    assert response.status_code == 200
    assert session.call_times[1] - session.call_times[0] >= 10.0
    assert clock.sleeps == [10.0]
    assert record["attempt_log"][0]["decision"] == "retry_after"
    assert record["attempt_log"][0]["delay_seconds"] == 10.0
    assert session.responses[0].closed


def test_retry_after_zero_still_respects_request_interval(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(503, {"Retry-After": "0"}), ok(VALID_XML)]}, clock
    )
    acq._get_with_retries(
        session, acq.Throttle(10.0), make_policy(), URL_XML, acq._new_record(URL_XML)
    )
    assert session.call_times[1] - session.call_times[0] >= 10.0


def test_retry_after_over_budget_defers_without_waiting_or_retrying(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(429, {"Retry-After": "500"}), ok(VALID_XML)]}, clock
    )
    record = acq._new_record(URL_XML)
    with pytest.raises(acq.DeferredError, match="exceeds"):
        acq._get_with_retries(
            session, acq.Throttle(3.0), make_policy(max_retry_after=120.0), URL_XML, record
        )
    assert session.calls == [URL_XML]
    assert clock.sleeps == []
    assert record["attempt_log"][-1]["decision"] == "defer_retry_after_over_budget"


def test_deferred_url_is_recorded_as_deferred_not_success(tmp_path, clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(429, {"Retry-After": "500"})]}, clock
    )
    record = fetch(tmp_path / "out", URL_XML, session)
    assert record["outcome"] == "deferred"
    assert record["transport_status"] == "failed"
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES


def test_deferral_halts_run_and_later_urls_are_not_requested(tmp_path, use_session):
    out = tmp_path / "out"
    session = use_session(
        {
            URL_XML: [FakeResponse(429, {"Retry-After": "9999"})],
            URL_OTHER: [ok(VALID_XML)],
        }
    )
    assert run_main(out, URL_XML, URL_OTHER) == 1
    assert session.calls == [URL_XML]
    entries = load_manifest(out)["entries"]
    assert [entry["outcome"] for entry in entries] == ["deferred", "not_attempted"]


def test_backoff_used_without_retry_after(clock):
    session = FakeSession({URL_XML: [FakeResponse(503), ok(VALID_XML)]}, clock)
    record = acq._new_record(URL_XML)
    acq._get_with_retries(session, acq.Throttle(3.0), make_policy(), URL_XML, record)
    assert clock.sleeps == [5.0]
    assert record["attempt_log"][0]["decision"] == "retry_backoff"


def test_unparseable_retry_after_falls_back_to_backoff(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(503, {"Retry-After": "soon"}), ok(VALID_XML)]}, clock
    )
    acq._get_with_retries(session, acq.Throttle(3.0), make_policy(), URL_XML, acq._new_record(URL_XML))
    assert clock.sleeps == [5.0]


def test_exhausted_retryable_status_returns_last_response(clock):
    session = FakeSession(
        {URL_XML: [FakeResponse(503), FakeResponse(503), FakeResponse(503)]}, clock
    )
    record = acq._new_record(URL_XML)
    response = acq._get_with_retries(session, acq.Throttle(3.0), make_policy(), URL_XML, record)
    assert response.status_code == 503
    assert record["attempts"] == 3
    assert record["attempt_log"][-1]["decision"] == "return_retryable_status_exhausted"
    assert clock.sleeps == [5.0, 10.0]


def test_network_errors_are_retried_then_exhausted(clock):
    error = requests.ConnectionError("simulated")
    session = FakeSession({URL_XML: [error, error, error]}, clock)
    with pytest.raises(acq.AcquisitionError, match="exhausted 3 attempts"):
        acq._get_with_retries(
            session, acq.Throttle(3.0), make_policy(), URL_XML, acq._new_record(URL_XML)
        )
    assert clock.sleeps == [5.0, 10.0]


# --------------------------------------------------------------------------
# Rate limiting
# --------------------------------------------------------------------------


def test_throttle_spaces_request_starts_at_least_interval_apart(clock):
    throttle = acq.Throttle(3.0)
    starts = []
    for _ in range(3):
        throttle.wait()
        starts.append(clock.now)
        clock.now += 0.5  # simulated request duration
    gaps = [later - earlier for earlier, later in itertools.pairwise(starts)]
    assert all(gap >= 3.0 for gap in gaps)


def test_main_spaces_requests_across_urls(tmp_path, use_session, clock):
    session = use_session({URL_XML: [ok(VALID_XML)], URL_OTHER: [ok(VALID_XML)]})
    assert run_main(tmp_path / "out", URL_XML, URL_OTHER) == 0
    assert session.call_times[1] - session.call_times[0] >= 3.0


# --------------------------------------------------------------------------
# Acquisition, SHA-256 integrity, transport fields
# --------------------------------------------------------------------------


def test_stored_bytes_are_exact_and_hashed(tmp_path, clock):
    body = gzip.compress(VALID_XML, mtime=0)
    session = FakeSession(
        {URL_XML: [ok(body, headers={"Content-Encoding": "gzip"})]}, clock
    )
    record = fetch(tmp_path / "out", URL_XML, session)
    assert record["outcome"] == "rejected"
    assert record["reason"] == "unsupported_content_encoding:gzip"
    assert record["file_path"].startswith("quarantine/")
    stored = (tmp_path / "out" / record["file_path"]).read_bytes()
    assert stored == body
    assert record["sha256"] == hashlib.sha256(body).hexdigest()
    assert "stored_bytes_are_content_encoded:gzip" in record["warnings"]


def test_transport_technical_and_legal_fields_are_separate(tmp_path, clock):
    record = acquire_valid(tmp_path / "out", clock)
    assert record["transport_status"] == "ok"
    assert record["technical_validation"]["status"] == "valid"
    assert record["legal_source_verification"] == "not_performed"


def test_truncated_transfer_is_not_committed(tmp_path, clock):
    out = tmp_path / "out"
    session = FakeSession(
        {URL_XML: [FakeResponse(200, {"Content-Type": "application/xml",
                                      "Content-Length": "999"}, VALID_XML)]},
        clock,
    )
    record = fetch(out, URL_XML, session)
    assert record["outcome"] == "error"
    assert "truncated" in record["reason"]
    assert not (out / f"{stem_of(URL_XML)}.xml").exists()
    assert list(out.glob(".*.partial")) == []


def test_body_over_max_bytes_is_rejected(tmp_path, clock):
    session = FakeSession({URL_XML: [ok(VALID_XML)]}, clock)
    record = fetch(tmp_path / "out", URL_XML, session, max_bytes=10)
    assert record["outcome"] == "error"
    assert "exceeds max-bytes" in record["reason"]


def test_http_404_is_rejected_and_transport_recorded_ok(tmp_path, clock):
    session = FakeSession({URL_XML: [FakeResponse(404, {}, b"not found")]}, clock)
    record = fetch(tmp_path / "out", URL_XML, session)
    assert record["outcome"] == "rejected"
    assert record["reason"] == "http_status_404"
    assert record["transport_status"] == "ok"


def test_valid_pdf_is_acquired_with_technical_validity(tmp_path, clock):
    session = FakeSession({URL_PDF: [ok(make_pdf_bytes(), "application/pdf")]}, clock)
    record = fetch(tmp_path / "out", URL_PDF, session)
    assert record["outcome"] == "acquired"
    assert record["technical_validation"]["status"] == "valid"


def test_html_served_as_pdf_is_rejected(tmp_path, clock):
    session = FakeSession(
        {URL_PDF: [ok(b"<html><body>hi</body></html>", "application/pdf")]}, clock
    )
    record = fetch(tmp_path / "out", URL_PDF, session)
    assert record["outcome"] == "rejected"
    assert record["reason"] == "unexpected_html"


def test_unexpected_content_type_is_rejected(tmp_path, clock):
    session = FakeSession({URL_XML: [ok(b"{}", "application/json")]}, clock)
    record = fetch(tmp_path / "out", URL_XML, session)
    assert record["outcome"] == "rejected"
    assert record["reason"] == "unexpected_content_type"


# --------------------------------------------------------------------------
# Document validation: PDF, XML, challenge pages
# --------------------------------------------------------------------------


def test_valid_pdf_passes_structural_check(tmp_path):
    path = tmp_path / "ok.pdf"
    path.write_bytes(make_pdf_bytes())
    assert acq.validate_structure(path, "application/pdf")[0] == "valid"


def test_invalid_pdf_structure_is_rejected(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.4\n" + b"garbage " * 20)
    assert acq.validate_structure(path, "application/pdf")[0] == "invalid"


def test_invalid_pdf_served_is_quarantined(tmp_path, clock):
    body = b"%PDF-1.4\n" + b"garbage " * 20
    session = FakeSession({URL_PDF: [ok(body, "application/pdf")]}, clock)
    record = fetch(tmp_path / "out", URL_PDF, session)
    assert record["outcome"] == "rejected"
    assert record["reason"].startswith("invalid_document")
    assert record["file_path"].startswith("quarantine/")


@pytest.mark.parametrize(
    "body",
    [b"<act><article></act>", b"not xml at all", b""],
    ids=["mismatched-tags", "plain-text", "empty"],
)
def test_malformed_xml_is_invalid(tmp_path, body):
    path = tmp_path / "bad.xml"
    path.write_bytes(body)
    assert acq.validate_structure(path, "application/xml")[0] == "invalid"


def test_well_formed_xml_is_valid(tmp_path):
    path = tmp_path / "good.xml"
    path.write_bytes(VALID_XML)
    assert acq.validate_structure(path, "text/xml")[0] == "valid"


def test_xml_external_entity_is_not_expanded(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET-VALUE", encoding="utf-8")
    doc = tmp_path / "doc.xml"
    doc.write_text(
        '<?xml version="1.0"?>\n'
        f'<!DOCTYPE act [<!ENTITY ext SYSTEM "{secret.as_uri()}">]>\n'
        "<act>&ext;</act>\n",
        encoding="utf-8",
    )
    root = etree.parse(str(doc), acq._xml_parser()).getroot()
    assert b"TOPSECRET-VALUE" not in etree.tostring(root)


def test_external_dtd_is_not_loaded(tmp_path):
    doc = tmp_path / "dtd.xml"
    doc.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE act SYSTEM "https://eur-lex.europa.eu/evil.dtd">\n'
        "<act/>\n",
        encoding="utf-8",
    )
    assert acq.validate_structure(doc, "application/xml")[0] == "valid"


@pytest.mark.parametrize(
    "body, content_type, allow_html",
    [
        (CHALLENGE_XML, "application/xml", False),
        (b"<html><head><title>Just a moment</title></head></html>", "text/html", True),
        (b"<html><head><title>Error</title></head></html>", "text/html", False),
    ],
    ids=["xml-challenge", "html-challenge-allowed", "html-error-not-allowed"],
)
def test_challenge_and_error_pages_are_rejected(tmp_path, clock, body, content_type, allow_html):
    session = FakeSession({URL_XML: [ok(body, content_type)]}, clock)
    record = fetch(tmp_path / "out", URL_XML, session, allow_html=allow_html)
    assert record["outcome"] == "rejected"
    assert record["file_path"].startswith("quarantine/")


# --------------------------------------------------------------------------
# Existing files: valid, corrupted, quarantined, unverifiable
# --------------------------------------------------------------------------


def test_verified_existing_file_is_skipped_without_request(tmp_path, clock):
    out = tmp_path / "out"
    acquire_valid(out, clock)
    session = FakeSession({}, clock)
    record = fetch(out, URL_XML, session)
    assert record["outcome"] == "skipped_existing"
    assert record["outcome"] in acq.SUCCESS_OUTCOMES
    assert session.calls == []
    assert record["sha256"] == hashlib.sha256(VALID_XML).hexdigest()


def test_corrupted_existing_file_is_not_success_and_not_overwritten(tmp_path, clock):
    out = tmp_path / "out"
    first = acquire_valid(out, clock)
    doc = out / first["file_path"]
    corrupted = VALID_XML.replace(b"Text", b"Evil")
    doc.write_bytes(corrupted)
    session = FakeSession({}, clock)
    record = fetch(out, URL_XML, session)
    assert record["outcome"] == "existing_unverified"
    assert "sha256 mismatch" in record["reason"]
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES
    assert session.calls == []
    assert doc.read_bytes() == corrupted


def test_missing_provenance_is_not_success(tmp_path, clock):
    out = tmp_path / "out"
    acquire_valid(out, clock)
    (out / "provenance" / f"{stem_of(URL_XML)}.json").unlink()
    record = fetch(out, URL_XML, FakeSession({}, clock))
    assert record["outcome"] == "existing_unverified"
    assert "missing provenance" in record["reason"]


@pytest.mark.parametrize(
    "field, value, expected",
    [
        ("requested_url", URL_OTHER, "requested_url does not match"),
        ("status", "quarantined", "not 'accepted'"),
        ("sha256", "0" * 64, "sha256 mismatch"),
        ("sha256", "not-a-digest", "no valid sha256"),
        ("size_bytes", 3, "size does not match"),
        ("file_path", "other.xml", "file_path does not match"),
    ],
)
def test_tampered_provenance_is_not_success(tmp_path, clock, field, value, expected):
    out = tmp_path / "out"
    acquire_valid(out, clock)
    prov_path = out / "provenance" / f"{stem_of(URL_XML)}.json"
    meta = json.loads(prov_path.read_text(encoding="utf-8"))
    meta[field] = value
    prov_path.write_text(json.dumps(meta), encoding="utf-8")
    record = fetch(out, URL_XML, FakeSession({}, clock))
    assert record["outcome"] == "existing_unverified"
    assert expected in record["reason"]
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES


def test_quarantined_document_never_counts_as_success(tmp_path, clock):
    out = tmp_path / "out"
    session = FakeSession({URL_XML: [ok(CHALLENGE_XML)]}, clock)
    record = fetch(out, URL_XML, session)
    assert record["outcome"] == "rejected"
    assert record["reason"].startswith("challenge_or_error_page")
    assert record["file_path"].startswith("quarantine/")
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES

    again = FakeSession({}, clock)
    second = fetch(out, URL_XML, again)
    assert second["outcome"] == "existing_quarantined"
    assert second["outcome"] not in acq.SUCCESS_OUTCOMES
    assert again.calls == []


def test_run_with_quarantined_document_exits_nonzero(tmp_path, use_session):
    out = tmp_path / "out"
    use_session({URL_XML: [ok(CHALLENGE_XML)]})
    assert run_main(out, URL_XML) == 1
    assert run_main(out, URL_XML) == 1  # still not a success on rerun


def test_multiple_files_for_one_target_are_not_verified(tmp_path, clock):
    out = tmp_path / "out"
    out.mkdir()
    stem = stem_of(URL_XML)
    (out / f"{stem}.xml").write_bytes(VALID_XML)
    (out / f"{stem}.pdf").write_bytes(b"%PDF-1.4")
    record = fetch(out, URL_XML, FakeSession({}, clock))
    assert record["outcome"] == "existing_unverified"
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES


def test_document_without_provenance_is_never_accepted(tmp_path, clock):
    out = tmp_path / "out"
    out.mkdir()
    doc = out / f"{stem_of(URL_XML)}.xml"
    doc.write_bytes(VALID_XML)
    record = fetch(out, URL_XML, FakeSession({}, clock))
    assert record["outcome"] == "existing_unverified"
    assert "missing provenance" in record["reason"]
    assert doc.read_bytes() == VALID_XML


# --------------------------------------------------------------------------
# Crash recovery and orphans
# --------------------------------------------------------------------------


def test_interrupted_run_keeps_evidence_and_second_run_recovers(tmp_path, use_session):
    out = tmp_path / "out"
    use_session({URL_XML: [ok(VALID_XML)], URL_OTHER: [KeyboardInterrupt()]})
    with pytest.raises(KeyboardInterrupt):
        run_main(out, URL_XML, URL_OTHER)

    journals = list(out.glob("acquisition_journal_*.jsonl"))
    assert len(journals) == 1
    events = [json.loads(line) for line in journals[0].read_text(encoding="utf-8").splitlines()]
    kinds = [event["event"] for event in events]
    assert kinds[0] == "run_started"
    assert any(
        e["event"] == "url_done" and e["url"] == URL_XML and e["outcome"] == "acquired"
        for e in events
    )
    assert "run_finished" not in kinds
    assert manifests(out) == []
    stem = stem_of(URL_XML)
    assert (out / f"{stem}.xml").is_file()
    assert (out / "provenance" / f"{stem}.json").is_file()

    orphan = out / ".stale-partial.deadbeef.partial"
    orphan.write_bytes(b"half written")
    second = use_session({URL_OTHER: [ok(VALID_XML)]})
    assert run_main(out, URL_XML, URL_OTHER) == 0

    manifest = load_manifest(out)
    outcomes = {entry["requested_url"]: entry["outcome"] for entry in manifest["entries"]}
    assert outcomes == {URL_XML: "skipped_existing", URL_OTHER: "acquired"}
    assert second.calls == [URL_OTHER]
    assert {"path": orphan.name, "kind": "partial_file"} in manifest["orphans_at_start"]
    assert orphan.read_bytes() == b"half written"


def test_orphan_scan_reports_unpaired_files_without_deleting(tmp_path):
    out = tmp_path / "out"
    (out / "provenance").mkdir(parents=True)
    (out / f"{stem_of(URL_XML)}.xml").write_bytes(VALID_XML)
    (out / "provenance" / "ghost-00000000.json").write_text("{}", encoding="utf-8")
    (out / ".x-1.abc.partial").write_bytes(b"p")
    found = {(item["path"], item["kind"]) for item in acq._scan_orphans(out)}
    assert (f"{stem_of(URL_XML)}.xml", "document_without_provenance") in found
    assert ("provenance/ghost-00000000.json", "provenance_without_document") in found
    assert (".x-1.abc.partial", "partial_file") in found
    assert (out / ".x-1.abc.partial").exists()


def test_temporary_files_are_unique_and_never_clobber_predictable_names(tmp_path, clock):
    out = tmp_path / "out"
    out.mkdir()
    sentinel = out / f".{stem_of(URL_XML)}.{os.getpid()}.partial"
    sentinel.write_bytes(b"KEEP")
    record = fetch(out, URL_XML, FakeSession({URL_XML: [ok(VALID_XML)]}, clock))
    assert record["outcome"] == "acquired"
    assert sentinel.read_bytes() == b"KEEP"
    assert list(out.glob(".*.partial")) == [sentinel]


# --------------------------------------------------------------------------
# No-overwrite guarantees
# --------------------------------------------------------------------------


def test_commit_exclusive_refuses_existing_target(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.write_bytes(b"new")
    target.write_bytes(b"old")
    assert acq._commit_exclusive(source, target) is False
    assert target.read_bytes() == b"old"


class AppearingSession(FakeSession):
    """Creates the target file while the request is in flight."""

    def __init__(self, target: Path, clock: FakeClock) -> None:
        super().__init__({URL_XML: [ok(VALID_XML)]}, clock)
        self._target = target

    def get(self, url, **kwargs):
        self._target.write_bytes(b"SENTINEL")
        return super().get(url, **kwargs)


def test_target_appearing_during_run_is_not_overwritten(tmp_path, clock):
    out = tmp_path / "out"
    out.mkdir()
    target = out / f"{stem_of(URL_XML)}.xml"
    record = fetch(out, URL_XML, AppearingSession(target, clock))
    assert record["outcome"] == "refused_existing_target"
    assert record["outcome"] not in acq.SUCCESS_OUTCOMES
    assert target.read_bytes() == b"SENTINEL"


def test_manifest_is_never_overwritten(tmp_path):
    stamp = "20260101T000000000000Z"
    path = acq._write_manifest(tmp_path, stamp, {"run": 1})
    with pytest.raises(acq.AcquisitionError, match="not overwritten"):
        acq._write_manifest(tmp_path, stamp, {"run": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"run": 1}


def test_journal_is_never_overwritten(tmp_path):
    first = acq.Journal.create(tmp_path, "S1")
    first.append({"event": "run_started"})
    first.close()
    with pytest.raises(FileExistsError):
        acq.Journal.create(tmp_path, "S1")


def test_journal_persists_each_event_as_a_line(tmp_path):
    journal = acq.Journal.create(tmp_path, "S2")
    journal.append({"event": "one"})
    journal.append({"event": "two"})
    journal.close()
    lines = (tmp_path / "acquisition_journal_S2.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["event"] for line in lines] == ["one", "two"]


# --------------------------------------------------------------------------
# Manifest provenance and session hygiene
# --------------------------------------------------------------------------


def test_manifest_and_provenance_record_the_source_chain(tmp_path, use_session):
    out = tmp_path / "out"
    use_session({URL_OTHER: [FakeResponse(302, {"Location": URL_XML})], URL_XML: [ok(VALID_XML)]})
    assert run_main(out, URL_OTHER) == 0

    manifest = load_manifest(out)
    entry = manifest["entries"][0]
    assert entry["requested_url"] == URL_OTHER
    assert entry["final_url"] == URL_XML
    assert entry["redirect_chain"] == [{"from": URL_OTHER, "status": 302, "to": URL_XML}]
    assert [attempt["status"] for attempt in entry["attempt_log"]] == [302, 200]
    assert entry["sha256"] == hashlib.sha256(VALID_XML).hexdigest()
    assert entry["transport_status"] == "ok"
    assert entry["technical_validation"]["status"] == "valid"
    assert entry["legal_source_verification"] == "not_performed"

    assert manifest["legal_source_version"] is None
    assert manifest["legal_source_version_status"] == "not_established"
    assert manifest["legal_source_verification"] == "not_performed"
    assert manifest["tool_sha256"] == hashlib.sha256(SCRIPT_PATH.read_bytes()).hexdigest()
    assert (out / manifest["journal_file"]).is_file()

    prov = json.loads(
        (out / "provenance" / f"{stem_of(URL_OTHER)}.json").read_text(encoding="utf-8")
    )
    assert prov["status"] == "accepted"
    assert prov["requested_url"] == URL_OTHER
    assert prov["final_url"] == URL_XML
    assert prov["sha256"] == hashlib.sha256(VALID_XML).hexdigest()
    assert prov["tool_sha256"] == manifest["tool_sha256"]


def test_sessions_and_responses_are_closed(tmp_path, use_session):
    session = use_session(
        {
            URL_OTHER: [FakeResponse(503, {"Retry-After": "0"}), FakeResponse(302, {"Location": URL_XML})],
            URL_XML: [ok(VALID_XML)],
        }
    )
    assert run_main(tmp_path / "out", URL_OTHER) == 0
    assert session.closed
    assert session.responses and all(response.closed for response in session.responses)


def test_temporary_files_are_cleaned_after_failed_run(tmp_path, use_session):
    out = tmp_path / "out"
    use_session({URL_XML: [FakeResponse(200, {"Content-Type": "application/xml",
                                              "Content-Length": "999"}, VALID_XML)]})
    assert run_main(out, URL_XML) == 1
    assert list(out.glob(".*.partial")) == []


# --------------------------------------------------------------------------
# CLI numeric validation
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        ["--read-timeout", "inf"],
        ["--read-timeout", "nan"],
        ["--read-timeout", "0"],
        ["--read-timeout", "-5"],
        ["--max-retry-after", "inf"],
        ["--max-retry-after", "nan"],
        ["--max-retry-after", "-1"],
        ["--max-retry-after", "9999"],
        ["--min-interval", "2.9"],
        ["--min-interval", "inf"],
        ["--max-attempts", "0"],
        ["--max-attempts", "6"],
        ["--max-redirects", "-1"],
        ["--max-bytes", "0"],
    ],
)
def test_invalid_numeric_arguments_are_rejected(extra):
    with pytest.raises(SystemExit) as excinfo:
        acq.build_parser().parse_args(["--url", URL_XML, *extra])
    assert excinfo.value.code == 2


def test_valid_numeric_arguments_are_accepted():
    args = acq.build_parser().parse_args(
        ["--url", URL_XML, "--read-timeout", "60", "--max-retry-after", "0",
         "--min-interval", "3"]
    )
    assert args.read_timeout == 60.0
    assert args.max_retry_after == 0.0
    assert args.min_interval == 3.0


def test_final_attempt_retry_after_halts_run(tmp_path, use_session):
    session = use_session({URL_XML: [FakeResponse(429, {"Retry-After": "10"})],
                           URL_OTHER: [ok(VALID_XML)]})
    assert run_main(tmp_path / "out", URL_XML, URL_OTHER,
                    extra=("--max-attempts", "1")) == 1
    assert session.calls == [URL_XML]
    assert session.responses[0].closed
    assert [e["outcome"] for e in load_manifest(tmp_path / "out")["entries"]] == [
        "deferred", "not_attempted"
    ]


@pytest.mark.parametrize("field,value", [
    ("final_url", "https://example.com/doc"),
    ("http_status", 404),
    ("retrieved_at", "invalid"),
    ("retrieved_at", "2026-11-25T12:00:00"),
    ("media_type", None),
    ("media_type", "application/pdf"),
    ("content_encoding", "gzip"),
    ("legal_source_verification", "verified"),
])
def test_invalid_additional_provenance(tmp_path, clock, field, value):
    out = tmp_path / "out"
    acquire_valid(out, clock)
    path = out / "provenance" / f"{stem_of(URL_XML)}.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta[field] = value
    path.write_text(json.dumps(meta), encoding="utf-8")
    record = fetch(out, URL_XML, FakeSession({}, clock))
    assert record["outcome"] == "existing_unverified"
