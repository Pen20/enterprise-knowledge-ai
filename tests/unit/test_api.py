from fastapi.testclient import TestClient

from apps.api.main import create_app


EVIDENCE = [{
    "reference_id": "S1",
    "dataset_id": "eu_ai_act",
    "chunk_id": "test-chunk",
    "unit_id": "article-9",
    "title": "Article 9",
    "source_url": (
        "https://ai-act-service-desk.ec.europa.eu"
        "/en/ai-act/article-9"
    ),
    "verification_status": "legal_fidelity_not_verified",
    "text": "Test evidence.",
}]


class FakeEngine:

    def retrieve(self, question, source):
        return {
            "datasets": ["eu_ai_act"],
            "evidence": EVIDENCE,
        }

    def ask(self, question, source, mode):
        return {
            "status": "answered",
            "answer": "Test answer [S1]",
            "datasets": ["eu_ai_act"],
            "evidence": EVIDENCE,
            "trace": ["router", "render"],
            "citation_validation": {
                "valid": True,
                "errors": [],
            },
        }


def make_client():
    return TestClient(
        create_app(engine_factory=FakeEngine)
    )


def test_health():
    client = make_client()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_retrieve():
    client = make_client()

    response = client.post(
        "/retrieve",
        json={
            "question": "Explain Article 9",
            "source": "eu_ai_act",
        },
    )

    assert response.status_code == 200
    assert len(response.json()["evidence"]) == 1


def test_hybrid_ask():
    client = make_client()

    response = client.post(
        "/ask",
        json={
            "question": "Explain Article 9",
            "mode": "hybrid",
        },
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "hybrid"


def test_multi_agent_ask():
    client = make_client()

    response = client.post(
        "/ask",
        json={
            "question": "Compare frameworks",
            "mode": "multi_agent",
        },
    )

    assert response.status_code == 200
    assert response.json()["mode"] == "multi_agent"


def test_empty_question():
    client = make_client()

    response = client.post(
        "/ask",
        json={"question": "   "},
    )

    assert response.status_code == 422


def test_invalid_mode():
    client = make_client()

    response = client.post(
        "/ask",
        json={
            "question": "Test",
            "mode": "unknown",
        },
    )

    assert response.status_code == 422


def test_invalid_source():
    client = make_client()

    response = client.post(
        "/retrieve",
        json={
            "question": "Test",
            "source": "unknown",
        },
    )

    assert response.status_code == 422


def test_legal_warning():
    client = make_client()

    response = client.post(
        "/ask",
        json={"question": "Explain Article 9"},
    )

    assert response.status_code == 200
    assert any(
        "legal fidelity" in warning
        for warning in response.json()["warnings"]
    )


def test_busy_engine():
    app = create_app(engine_factory=FakeEngine)
    client = TestClient(app)

    lock = app.state.operation_lock
    lock.acquire()

    try:
        response = client.post(
            "/ask",
            json={"question": "Test question"},
        )

        assert response.status_code == 503
        assert response.headers["Retry-After"] == "10"

    finally:
        lock.release()


def test_openapi():
    client = make_client()

    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/ask" in response.json()["paths"]
    assert "/retrieve" in response.json()["paths"]
