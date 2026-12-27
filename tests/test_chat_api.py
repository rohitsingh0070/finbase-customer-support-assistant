"""FastAPI endpoint tests for Chat API, auth protection, PostgreSQL history, and errors."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.database import Base, configure_database, get_engine, reset_database_state  # noqa: E402
from backend.app.main import app  # noqa: E402


def _mock_rag_success(question: str, top_k: int = 8) -> dict:
    return {
        "question": question,
        "answer": "TDS is deducted at 10% above ₹40,000 [Source: sample_1.pdf, Page 2].",
        "citations": [{"source": "sample_1.pdf", "page": 2, "chunk_id": "sample_1_c0005_aaa"}],
        "retrieved_chunks": [
            {
                "chunk_id": "sample_1_c0005_aaa",
                "source": "sample_1.pdf",
                "page": 2,
                "section": "Section 3: TDS",
                "category": "fixed_deposits_wealth",
            }
        ],
        "status": "success",
        "grounded": True,
    }


def _setup_test_db(tmp_path: Path) -> None:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'chat_test.db'}"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-unit-tests-only-123456"
    get_settings.cache_clear()
    reset_database_state()
    configure_database(os.environ["DATABASE_URL"])
    Base.metadata.create_all(bind=get_engine())


def _register_and_headers(client: TestClient, email: str = "chat@example.com") -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"full_name": "Chat Tester", "email": email, "password": "Password123"},
    )
    assert resp.status_code == 201
    return {"X-CSRF-Token": resp.json()["csrf_token"]}


def test_root_and_detailed_health_and_openapi(tmp_path: Path) -> None:
    _setup_test_db(tmp_path)
    client = TestClient(app)

    assert client.get("/").status_code == 200
    health = client.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["application"] == "FinBase Customer Support Assistant"
    assert "database_connected" in payload["dependencies"]
    assert payload["dependencies"]["database_connected"] is True

    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/chat", "/api/conversations", "/api/auth/login", "/api/admin/documents/upload"):
        assert p in paths


def test_chat_requires_authentication(tmp_path: Path) -> None:
    _setup_test_db(tmp_path)
    client = TestClient(app)
    resp = client.post("/api/chat", json={"question": "Hello?"})
    assert resp.status_code == 401


def test_chat_success_auto_id_citations_and_history(tmp_path: Path) -> None:
    _setup_test_db(tmp_path)
    client = TestClient(app)
    headers = _register_and_headers(client)

    with patch("backend.app.routes.chat.generate_rag_answer", side_effect=_mock_rag_success) as mock_rag:
        resp = client.post(
            "/api/chat",
            json={"question": "What is the TDS threshold for fixed deposits?"},
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["conversation_id"].startswith("session_")
        assert data["grounded"] is True
        assert data["sources"][0]["document"] == "sample_1.pdf"

        cid = data["conversation_id"]
        follow = client.post(
            "/api/chat",
            json={"question": "What about senior citizens?", "conversation_id": cid},
            headers=headers,
        )
        assert follow.status_code == 200
        assert "TDS threshold" in mock_rag.call_args.kwargs["question"]

        convs = client.get("/api/conversations")
        assert convs.status_code == 200
        assert convs.json()["total"] == 1

        hist = client.get(f"/api/chat/{cid}/history")
        assert hist.status_code == 200
        assert hist.json()["message_count"] == 4

        deleted = client.delete(f"/api/chat/{cid}", headers=headers)
        assert deleted.status_code == 200
        assert client.get(f"/api/chat/{cid}/history").status_code == 404


def test_chat_validation_errors(tmp_path: Path) -> None:
    _setup_test_db(tmp_path)
    client = TestClient(app)
    headers = _register_and_headers(client)

    for bad_payload in (
        {"question": ""},
        {"question": "   \t\n  "},
        {},
        {"question": "a" * 1001},
        {"question": "valid?", "conversation_id": "bad id with spaces!"},
    ):
        resp = client.post("/api/chat", json=bad_payload, headers=headers)
        assert resp.status_code == 422
        assert resp.json()["error_type"] == "validation_error"


def test_chat_insufficient_context_and_llm_error_handling(tmp_path: Path) -> None:
    _setup_test_db(tmp_path)
    client = TestClient(app)
    headers = _register_and_headers(client)

    with patch(
        "backend.app.routes.chat.generate_rag_answer",
        return_value={
            "question": "Weather?",
            "answer": "The available FinBase documents do not provide enough information.",
            "citations": [],
            "retrieved_chunks": [],
            "status": "no_relevant_results",
            "grounded": False,
        },
    ):
        resp = client.post("/api/chat", json={"question": "What is the weather?"}, headers=headers)
        assert resp.status_code == 200
        assert resp.json()["status"] == "no_relevant_results"
        assert resp.json()["grounded"] is False

    with patch(
        "backend.app.routes.chat.generate_rag_answer",
        return_value={
            "question": "Rate?",
            "answer": "Unable to generate a response at this time.",
            "citations": [],
            "retrieved_chunks": [],
            "status": "llm_error",
            "error_type": "rate_limit_error",
            "error": "LLM rate limit exceeded.",
            "grounded": False,
        },
    ):
        err_resp = client.post("/api/chat", json={"question": "FD rate?"}, headers=headers)
        assert err_resp.status_code == 429

    with patch(
        "backend.app.routes.chat.generate_rag_answer",
        side_effect=RuntimeError("internal crash"),
    ):
        crash_resp = client.post("/api/chat", json={"question": "Crash?"}, headers=headers)
        assert crash_resp.status_code == 500
        assert "internal crash" not in crash_resp.json()["message"]
