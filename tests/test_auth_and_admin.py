"""Tests for Auth (JWT + HttpOnly + CSRF + sessions), ownership, and Admin PDF upload."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import patch

import fitz
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.database import Base, configure_database, get_engine, get_session_factory, reset_database_state  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import User  # noqa: E402
from backend.app.services.document_storage import LocalDocumentStorage  # noqa: E402
from backend.app.services.vector_store import get_chroma_client, get_or_create_collection  # noqa: E402


class _FakeEmbedModel:
    def encode(self, texts, batch_size=32, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False):
        if isinstance(texts, str):
            return [0.5, 0.5, 0.0, 0.0]
        return [[0.5, 0.5, 0.0, 0.0] for _ in texts]


def _setup_env(tmp_path: Path) -> None:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'auth_test.db'}"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-auth-tests-only-123456"
    os.environ["DOCUMENT_STORAGE_TYPE"] = "local"
    os.environ["DOCUMENT_LOCAL_DIR"] = str(tmp_path / "uploads")
    get_settings.cache_clear()
    reset_database_state()
    configure_database(os.environ["DATABASE_URL"])
    Base.metadata.create_all(bind=get_engine())


def _make_pdf_bytes(text: str = "FinBase test policy document with 6.50% rate.") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_register_login_duplicate_refresh_logout_and_csrf(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    client = TestClient(app)

    # Register
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Alice Smith", "email": "alice@example.com", "password": "Password123"},
    )
    assert reg.status_code == 201
    csrf = reg.json()["csrf_token"]
    assert reg.json()["user"]["role"] == "user"

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={"full_name": "Alice Two", "email": "alice@example.com", "password": "Password123"},
    )
    assert dup.status_code == 409

    # Protected /me works with cookie
    assert client.get("/api/auth/me").status_code == 200

    # Logout without CSRF header is blocked (403)
    assert client.post("/api/auth/logout").status_code == 403

    # Logout with CSRF clears cookies and revokes session
    out = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword1"},
    )
    assert bad_login.status_code == 401

    # Valid login + refresh rotation
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "Password123"},
    )
    assert ok_login.status_code == 200
    refreshed = client.post("/api/auth/refresh")
    assert refreshed.status_code == 200
    assert refreshed.json()["user"]["email"] == "alice@example.com"


def test_conversation_ownership_isolation(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    alice_client = TestClient(app)
    bob_client = TestClient(app)

    r_a = alice_client.post(
        "/api/auth/register",
        json={"full_name": "Alice", "email": "a@example.com", "password": "Password123"},
    )
    alice_headers = {"X-CSRF-Token": r_a.json()["csrf_token"]}

    r_b = bob_client.post(
        "/api/auth/register",
        json={"full_name": "Bob", "email": "b@example.com", "password": "Password123"},
    )
    bob_headers = {"X-CSRF-Token": r_b.json()["csrf_token"]}

    with patch(
        "backend.app.routes.chat.generate_rag_answer",
        return_value={
            "question": "q",
            "answer": "a",
            "citations": [],
            "retrieved_chunks": [],
            "status": "success",
            "grounded": True,
        },
    ):
        chat_a = alice_client.post("/api/chat", json={"question": "Alice private question"}, headers=alice_headers)
        assert chat_a.status_code == 200
        cid = chat_a.json()["conversation_id"]

    # Bob must NOT read or delete Alice's conversation.
    assert bob_client.get(f"/api/chat/{cid}/history").status_code == 403
    assert bob_client.delete(f"/api/chat/{cid}", headers=bob_headers).status_code == 403


def test_admin_pdf_upload_rbac_duplicate_and_delete(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    client = TestClient(app)

    # Normal user blocked from admin endpoints (403)
    reg = client.post(
        "/api/auth/register",
        json={"full_name": "Normal User", "email": "user@example.com", "password": "Password123"},
    )
    user_headers = {"X-CSRF-Token": reg.json()["csrf_token"]}
    assert client.get("/api/admin/documents").status_code == 403
    assert (
        client.post(
            "/api/admin/documents/upload",
            files={"file": ("test.pdf", _make_pdf_bytes(), "application/pdf")},
            headers=user_headers,
        ).status_code
        == 403
    )

    # Promote user to admin in test DB
    db = get_session_factory()()
    user = db.query(User).filter(User.email == "user@example.com").first()
    user.role = "admin"
    db.commit()
    db.close()

    # Re-login to get admin role claim in JWT
    login = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "Password123"},
    )
    admin_headers = {"X-CSRF-Token": login.json()["csrf_token"]}

    # Invalid file rejected (400)
    bad = client.post(
        "/api/admin/documents/upload",
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
        headers=admin_headers,
    )
    assert bad.status_code == 400

    # Isolated ChromaDB collection & fake model
    test_chroma = get_chroma_client(tmp_path / "chroma_upload_test")
    test_col = get_or_create_collection(test_chroma, "finbase_test_upload", "cosine")
    test_storage = LocalDocumentStorage(tmp_path / "uploads")

    from backend.app.services.query_embedding import QueryEmbeddingConfig
    fake_emb_cfg = QueryEmbeddingConfig(expected_dimension=4)

    with (
        patch("backend.app.routes.admin_documents.get_document_storage", return_value=test_storage),
        patch("backend.app.services.document_ingestion_service.load_query_embedding_config", return_value=fake_emb_cfg),
        patch("backend.app.services.document_ingestion_service.load_query_embedding_model", return_value=_FakeEmbedModel()),
        patch("backend.app.services.document_ingestion_service.get_chroma_client", return_value=test_chroma),
        patch("backend.app.services.document_ingestion_service.get_or_create_collection", return_value=test_col),
    ):
        pdf_bytes = _make_pdf_bytes()
        up = client.post(
            "/api/admin/documents/upload",
            files={"file": ("policy.pdf", pdf_bytes, "application/pdf")},
            data={"category": "fixed_deposits_wealth"},
            headers=admin_headers,
        )
        assert up.status_code == 201
        doc = up.json()
        assert doc["processing_status"] == "completed"
        assert doc["chunk_count"] >= 1
        assert test_col.count() == doc["chunk_count"]

        # Duplicate PDF rejected (409)
        dup_up = client.post(
            "/api/admin/documents/upload",
            files={"file": ("policy_copy.pdf", pdf_bytes, "application/pdf")},
            headers=admin_headers,
        )
        assert dup_up.status_code == 409

        # Delete removes chunks from ChromaDB, file from storage, and row from DB
        del_resp = client.delete(f"/api/admin/documents/{doc['id']}", headers=admin_headers)
        assert del_resp.status_code == 200
        assert test_col.count() == 0
        assert client.get("/api/admin/documents").json()["total"] == 0
