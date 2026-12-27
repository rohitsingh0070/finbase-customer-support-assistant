"""Tests for the Stage 1 FinBase FastAPI backend."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

# Ensure the project root is importable when running `pytest` directly.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.main import app

client = TestClient(app)


def test_read_root() -> None:
    """GET / should return 200 with welcome and app metadata."""
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["application"] == "FinBase Customer Support Assistant"
    assert "message" in payload
    assert "version" in payload
    assert "environment" in payload


def test_health_check() -> None:
    """GET /health should return 200 with a healthy status."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["application"] == "FinBase Customer Support Assistant"
    assert "environment" in payload


def test_cors_allows_local_frontend() -> None:
    """CORS headers should allow requests from the local Vite dev server."""
    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
