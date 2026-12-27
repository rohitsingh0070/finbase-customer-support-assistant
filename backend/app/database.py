"""SQLAlchemy 2.x database engine, session management, and Neon health checks."""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Shared declarative base for all FinBase PostgreSQL ORM models."""


def normalize_database_url(raw_url: str) -> str:
    """Ensure PostgreSQL URLs use the Psycopg 3 driver (``postgresql+psycopg://``)."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def build_engine(database_url: str) -> Engine:
    """Create a SQLAlchemy engine tuned for Neon pooled PostgreSQL or SQLite tests."""
    normalized = normalize_database_url(database_url)
    if normalized.startswith("sqlite"):
        return create_engine(
            normalized,
            connect_args={"check_same_thread": False},
            future=True,
        )
    return create_engine(
        normalized,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def configure_database(database_url: str | None = None) -> tuple[Engine, sessionmaker[Session]]:
    """Initialize (or reconfigure) the global engine and session factory."""
    global _engine, _session_factory
    url = database_url if database_url is not None else get_settings().database_url
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Add your Neon PostgreSQL connection string to backend/.env."
        )
    _engine = build_engine(url)
    _session_factory = sessionmaker(
        bind=_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    return _engine, _session_factory


def get_engine() -> Engine:
    if _engine is None:
        configure_database()
    assert _engine is not None
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        configure_database()
    assert _session_factory is not None
    return _session_factory


def reset_database_state() -> None:
    """Clear cached engine/session factory (used in tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    try:
        factory = get_session_factory()
    except RuntimeError as exc:
        logger.error("Database unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured. Check DATABASE_URL in backend/.env.",
        ) from exc

    db = factory()
    try:
        yield db
    finally:
        db.close()


def check_database_health() -> dict[str, Any]:
    """Safely verify database connectivity without exposing credentials."""
    try:
        if _engine is None:
            if not get_settings().database_url:
                return {"configured": False, "connected": False}
            configure_database()
        assert _engine is not None
        with _engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"configured": True, "connected": True}
    except Exception as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return {"configured": bool(get_settings().database_url), "connected": False}
