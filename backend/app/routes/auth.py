"""Authentication API routes: register, login, logout, me, and refresh."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas.auth_schema import AuthResponse, LoginRequest, RegisterRequest, UserPublic
from ..services.auth_service import (
    CSRF_COOKIE_NAME,
    CSRF_HEADER_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    create_access_token,
    create_refresh_session,
    get_current_user,
    hash_password,
    revoke_refresh_session,
    set_auth_cookies,
    verify_and_rotate_refresh_session,
    verify_csrf,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new FinBase customer account",
)
def register(
    payload: RegisterRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    normalized_email = str(payload.email).strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    access_token = create_access_token(user)
    refresh_token, _ = create_refresh_session(db, user)
    csrf_token = set_auth_cookies(response, access_token, refresh_token)

    return AuthResponse(
        user=UserPublic.model_validate(user),
        csrf_token=csrf_token,
        message="Account created successfully.",
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Sign in with email and password",
)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    normalized_email = str(payload.email).strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    access_token = create_access_token(user)
    refresh_token, _ = create_refresh_session(db, user)
    csrf_token = set_auth_cookies(response, access_token, refresh_token)

    return AuthResponse(
        user=UserPublic.model_validate(user),
        csrf_token=csrf_token,
        message="Signed in successfully.",
    )


@router.post(
    "/logout",
    summary="Revoke refresh session and clear authentication cookies",
)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    verify_csrf(request)
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    revoke_refresh_session(db, refresh_token)
    clear_auth_cookies(response)
    return {"status": "success", "message": "Signed out successfully."}


@router.get(
    "/me",
    response_model=UserPublic,
    summary="Return the currently authenticated user's profile",
)
def get_me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
) -> UserPublic:
    # Re-expose CSRF token on session restore so cross-port localhost/127.0.0.1
    # refreshes retain a valid X-CSRF-Token header in memory.
    import secrets
    from ..config import get_settings

    csrf_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not csrf_token:
        cfg = get_settings()
        csrf_token = secrets.token_urlsafe(32)
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=csrf_token,
            httponly=False,
            secure=cfg.cookie_secure,
            samesite=cfg.cookie_samesite,
            max_age=cfg.refresh_token_expire_days * 86400,
            path="/",
        )
    response.headers[CSRF_HEADER_NAME] = csrf_token
    return UserPublic.model_validate(current_user)


@router.post(
    "/refresh",
    response_model=AuthResponse,
    summary="Rotate refresh session and issue a new short-lived access token",
)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing.",
        )

    user, new_refresh_token = verify_and_rotate_refresh_session(db, refresh_token)
    access_token = create_access_token(user)
    csrf_token = set_auth_cookies(response, access_token, new_refresh_token)

    return AuthResponse(
        user=UserPublic.model_validate(user),
        csrf_token=csrf_token,
        message="Session refreshed.",
    )
