"""Application configuration loaded safely from environment variables."""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Resolve backend/.env relative to this file so it loads regardless of cwd.
BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"

load_dotenv(dotenv_path=ENV_FILE, override=False)


def _parse_cors_origins(raw_origins: str) -> list[str]:
    """Parse a comma-separated list of allowed CORS origins."""
    origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    return origins or ["http://localhost:5173"]


class Settings(BaseModel):
    """Validated runtime settings for the FinBase backend."""

    app_name: str = Field(default="FinBase Customer Support Assistant")
    environment: str = Field(default="development")
    app_version: str = Field(default="0.2.0")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    max_question_length: int = Field(default=1000, gt=0)
    conversation_history_limit: int = Field(default=10, gt=0)
    max_conversations: int = Field(default=200, gt=0)
    rag_top_k: int = Field(default=8, ge=1, le=10)

    # Neon PostgreSQL
    database_url: str = Field(default="", repr=False)

    # Authentication & Cookies
    jwt_secret_key: str = Field(default="", repr=False)
    access_token_expire_minutes: int = Field(default=15, gt=0)
    refresh_token_expire_days: int = Field(default=7, gt=0)
    cookie_secure: bool = Field(default=False)
    cookie_samesite: str = Field(default="lax")
    csrf_protection_enabled: bool = Field(default=True)

    # Document Upload & Storage
    document_storage_type: str = Field(default="local")
    document_local_dir: str = Field(default="backend/data/uploads")
    document_storage_bucket: str = Field(default="")
    document_storage_access_key: str = Field(default="", repr=False)
    document_storage_secret_key: str = Field(default="", repr=False)
    document_storage_endpoint_url: str = Field(default="")
    document_storage_region: str = Field(default="auto")
    max_upload_size_mb: int = Field(default=20, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance built from environment variables."""
    env = os.getenv("ENVIRONMENT", "development").strip().lower()
    raw_origins = os.getenv("CORS_ORIGINS") or os.getenv(
        "FRONTEND_URL", "http://localhost:5173"
    )
    raw_secure = os.getenv("COOKIE_SECURE", "").strip().lower()
    cookie_secure = (
        raw_secure in ("1", "true", "yes")
        if raw_secure
        else env == "production"
    )
    raw_csrf = os.getenv("CSRF_PROTECTION_ENABLED", "true").strip().lower()
    return Settings(
        app_name=os.getenv("APP_NAME", "FinBase Customer Support Assistant"),
        environment=env,
        app_version=os.getenv("APP_VERSION", "0.2.0"),
        cors_origins=_parse_cors_origins(raw_origins),
        max_question_length=int(os.getenv("MAX_QUESTION_LENGTH", "1000")),
        conversation_history_limit=int(os.getenv("CONVERSATION_HISTORY_LIMIT", "10")),
        max_conversations=int(os.getenv("MAX_CONVERSATIONS", "200")),
        rag_top_k=int(os.getenv("RAG_TOP_K", "8")),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        jwt_secret_key=os.getenv("JWT_SECRET_KEY", "").strip(),
        access_token_expire_minutes=int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15")),
        refresh_token_expire_days=int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7")),
        cookie_secure=cookie_secure,
        cookie_samesite=os.getenv("COOKIE_SAMESITE", "lax").strip().lower(),
        csrf_protection_enabled=raw_csrf not in ("0", "false", "no"),
        document_storage_type=os.getenv("DOCUMENT_STORAGE_TYPE", "local").strip().lower(),
        document_local_dir=os.getenv("DOCUMENT_LOCAL_DIR", "backend/data/uploads").strip(),
        document_storage_bucket=os.getenv("DOCUMENT_STORAGE_BUCKET", "").strip(),
        document_storage_access_key=os.getenv("DOCUMENT_STORAGE_ACCESS_KEY", "").strip(),
        document_storage_secret_key=os.getenv("DOCUMENT_STORAGE_SECRET_KEY", "").strip(),
        document_storage_endpoint_url=os.getenv("DOCUMENT_STORAGE_ENDPOINT_URL", "").strip(),
        document_storage_region=os.getenv("DOCUMENT_STORAGE_REGION", "auto").strip(),
        max_upload_size_mb=int(os.getenv("MAX_UPLOAD_SIZE_MB", "20")),
    )
