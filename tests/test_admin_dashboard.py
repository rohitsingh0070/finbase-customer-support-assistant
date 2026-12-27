"""Tests for protected Admin Dashboard APIs, RBAC, users, eval jobs, and health."""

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
from backend.app.database import Base, configure_database, get_engine, get_session_factory, reset_database_state  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import User  # noqa: E402
from backend.app.routes.admin_dashboard import _detect_eval_warning  # noqa: E402
from backend.app.services import evaluation_jobs  # noqa: E402


def _setup_env(tmp_path: Path) -> None:
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp_path / 'admin_dash.db'}"
    os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-admin-dashboard-123456"
    get_settings.cache_clear()
    reset_database_state()
    configure_database(os.environ["DATABASE_URL"])
    Base.metadata.create_all(bind=get_engine())


def _create_admin_client(client: TestClient, email: str = "admin@example.com") -> dict[str, str]:
    client.post(
        "/api/auth/register",
        json={"full_name": "Admin User", "email": email, "password": "Password123"},
    )
    db = get_session_factory()()
    u = db.query(User).filter(User.email == email).first()
    u.role = "admin"
    db.commit()
    db.close()
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert login.status_code == 200
    return {"X-CSRF-Token": login.json()["csrf_token"]}


def test_admin_endpoints_block_unauth_and_regular_users(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    client = TestClient(app)

    for path in (
        "/api/admin/overview",
        "/api/admin/users",
        "/api/admin/conversations",
        "/api/admin/evaluation/summary",
        "/api/admin/system/health",
    ):
        assert client.get(path).status_code == 401

    client.post(
        "/api/auth/register",
        json={"full_name": "Normal", "email": "normal@example.com", "password": "Password123"},
    )
    for path in (
        "/api/admin/overview",
        "/api/admin/users",
        "/api/admin/conversations",
        "/api/admin/evaluation/summary",
        "/api/admin/system/health",
    ):
        assert client.get(path).status_code == 403


def test_admin_overview_users_conversations_and_self_protection(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    client = TestClient(app)
    headers = _create_admin_client(client)

    # Overview returns real stats
    ov = client.get("/api/admin/overview")
    assert ov.status_code == 200
    assert ov.json()["stats"]["total_users"] == 1
    assert "password_hash" not in ov.text

    # Users list hides password_hash and supports search/filter
    users = client.get("/api/admin/users?search=admin&role=admin")
    assert users.status_code == 200
    assert users.json()["total"] == 1
    admin_id = users.json()["users"][0]["id"]
    assert "password_hash" not in users.text

    # Admin cannot deactivate self or remove last admin role
    assert client.patch(f"/api/admin/users/{admin_id}", json={"is_active": False}, headers=headers).status_code == 400
    assert client.patch(f"/api/admin/users/{admin_id}", json={"role": "user"}, headers=headers).status_code == 400

    # Conversations pagination
    convs = client.get("/api/admin/conversations?page=1&page_size=10")
    assert convs.status_code == 200
    assert convs.json()["total"] == 0

    # System health never leaks secrets
    health = client.get("/api/admin/system/health")
    assert health.status_code == 200
    assert "test-secret-key" not in health.text
    assert health.json()["postgresql"]["connected"] is True


def test_evaluation_summary_warning_and_duplicate_job_prevention(tmp_path: Path) -> None:
    _setup_env(tmp_path)
    client = TestClient(app)
    headers = _create_admin_client(client)

    # Stale warning detector
    assert _detect_eval_warning(None) is not None
    assert _detect_eval_warning({"llm_related_failures": 3}) is not None
    assert _detect_eval_warning({"llm_related_failures": 0, "case_results": []}) is None

    summary = client.get("/api/admin/evaluation/summary")
    assert summary.status_code == 200
    assert "retrieval" in summary.json()
    assert "rag" in summary.json()

    # Duplicate simultaneous run prevented (409)
    with evaluation_jobs._LOCK:
        evaluation_jobs._ACTIVE_JOB_ID = "eval_fake_running"
    try:
        dup = client.post("/api/admin/evaluation/run", headers=headers)
        assert dup.status_code == 409
    finally:
        with evaluation_jobs._LOCK:
            evaluation_jobs._ACTIVE_JOB_ID = None

    # Starting a job returns 202 (worker mocked to avoid live API call in unit tests)
    with patch("backend.app.services.evaluation_jobs._run_evaluation_worker"):
        started = client.post("/api/admin/evaluation/run", headers=headers)
        assert started.status_code == 202
        job_id = started.json()["job_id"]
        assert client.get(f"/api/admin/evaluation/status/{job_id}").status_code == 200
        with evaluation_jobs._LOCK:
            evaluation_jobs._ACTIVE_JOB_ID = None
