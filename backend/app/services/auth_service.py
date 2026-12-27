"""Authentication service: bcrypt hashing, JWT access tokens, revocable sessions, CSRF."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import get_db
from ..models import User, UserSession

ACCESS_COOKIE_NAME = "finbase_access_token"
REFRESH_COOKIE_NAME = "finbase_refresh_token"
CSRF_COOKIE_NAME = "finbase_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
JWT_ALGORITHM = "HS256"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    """Ensure SQLite naive datetimes compare cleanly with UTC-aware datetimes."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(password: str) -> str:
    """Hash a plain-text password with bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plain-text password against its stored bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def hash_token(token: str) -> str:
    """Store only SHA-256 hashes of opaque refresh tokens in PostgreSQL."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _get_jwt_secret(settings: Settings) -> str:
    if not settings.jwt_secret_key:
        raise RuntimeError(
            "JWT_SECRET_KEY is not configured. Generate a strong secret and set it in backend/.env."
        )
    return settings.jwt_secret_key


def create_access_token(user: User, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    now = _utcnow()
    payload: dict[str, Any] = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(cfg), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, _get_jwt_secret(cfg), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token payload.",
        )
    return payload


def create_refresh_session(
    db: Session,
    user: User,
    settings: Settings | None = None,
) -> tuple[str, UserSession]:
    """Create a revocable refresh session row in PostgreSQL and return raw token."""
    cfg = settings or get_settings()
    raw_token = secrets.token_urlsafe(48)
    session_row = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_token),
        expires_at=_utcnow() + timedelta(days=cfg.refresh_token_expire_days),
    )
    db.add(session_row)
    db.commit()
    db.refresh(session_row)
    return raw_token, session_row


def verify_and_rotate_refresh_session(
    db: Session,
    raw_refresh_token: str,
    settings: Settings | None = None,
) -> tuple[User, str]:
    """Validate an active refresh token, revoke it, and issue a rotated session."""
    cfg = settings or get_settings()
    token_hash = hash_token(raw_refresh_token)
    session_row = (
        db.query(UserSession)
        .filter(UserSession.refresh_token_hash == token_hash)
        .first()
    )
    if session_row is None or session_row.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session is invalid or has been revoked.",
        )
    if _as_utc(session_row.expires_at) <= _utcnow():
        session_row.revoked_at = _utcnow()
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session has expired. Please log in again.",
        )

    user = db.query(User).filter(User.id == session_row.user_id).first()
    if user is None or not user.is_active:
        session_row.revoked_at = _utcnow()
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is unavailable.",
        )

    session_row.revoked_at = _utcnow()
    new_raw = secrets.token_urlsafe(48)
    new_row = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(new_raw),
        expires_at=_utcnow() + timedelta(days=cfg.refresh_token_expire_days),
    )
    db.add(new_row)
    db.commit()
    return user, new_raw


def revoke_refresh_session(db: Session, raw_refresh_token: str | None) -> None:
    """Revoke the given refresh session if present."""
    if not raw_refresh_token:
        return
    token_hash = hash_token(raw_refresh_token)
    row = (
        db.query(UserSession)
        .filter(UserSession.refresh_token_hash == token_hash, UserSession.revoked_at.is_(None))
        .first()
    )
    if row is not None:
        row.revoked_at = _utcnow()
        db.commit()


def set_auth_cookies(
    response: Response,
    access_token: str,
    refresh_token: str,
    settings: Settings | None = None,
) -> str:
    """Set HttpOnly access/refresh cookies plus a readable double-submit CSRF cookie."""
    cfg = settings or get_settings()
    csrf_token = secrets.token_urlsafe(32)

    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
        max_age=cfg.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
        max_age=cfg.refresh_token_expire_days * 86400,
        path="/api/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=cfg.cookie_secure,
        samesite=cfg.cookie_samesite,
        max_age=cfg.refresh_token_expire_days * 86400,
        path="/",
    )
    return csrf_token


def clear_auth_cookies(response: Response, settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/", samesite=cfg.cookie_samesite, secure=cfg.cookie_secure)
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/api/auth", samesite=cfg.cookie_samesite, secure=cfg.cookie_secure)
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", samesite=cfg.cookie_samesite, secure=cfg.cookie_secure)


def verify_csrf(request: Request) -> None:
    """Enforce double-submit CSRF validation on cookie-authenticated mutating requests."""
    settings = get_settings()
    if not settings.csrf_protection_enabled:
        return
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    # Skip CSRF check when caller authenticates purely via Authorization header.
    if request.headers.get("Authorization", "").startswith("Bearer "):
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME)
    csrf_header = request.headers.get(CSRF_HEADER_NAME)
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )


def _extract_access_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return request.cookies.get(ACCESS_COOKIE_NAME)


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Require an authenticated, active user (via HttpOnly cookie or Bearer JWT)."""
    token = _extract_access_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_access_token(token)
    user = db.query(User).filter(User.id == payload["sub"]).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Restrict access to authenticated users with the ``admin`` role."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return current_user
