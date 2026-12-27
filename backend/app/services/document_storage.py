"""Configurable persistent PDF storage service (local dev or S3-compatible production)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Protocol

from ..config import Settings, get_settings

logger = logging.getLogger(__name__)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent


def sanitize_filename(filename: str) -> str:
    """Strip path traversal and unsafe characters from an uploaded filename."""
    base = Path(filename or "document.pdf").name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = "document.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned += ".pdf"
    return cleaned[:180]


def validate_pdf_bytes(data: bytes, filename: str, max_size_mb: int = 20) -> None:
    """Validate file extension, size limit, and PDF magic header."""
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files (.pdf) are allowed.")
    if not data:
        raise ValueError("Uploaded file is empty.")
    max_bytes = max_size_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise ValueError(f"File exceeds maximum allowed size of {max_size_mb} MB.")
    if not data[:1024].lstrip().startswith(b"%PDF-"):
        raise ValueError("Uploaded file does not appear to be a valid PDF document.")


class DocumentStorageBackend(Protocol):
    def save(self, document_id: str, filename: str, data: bytes) -> str: ...
    def delete(self, stored_location: str) -> None: ...
    def materialize_local_path(self, stored_location: str, target_dir: Path) -> Path: ...


class LocalDocumentStorage:
    """Stores original PDFs on a persistent local directory (development)."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save(self, document_id: str, filename: str, data: bytes) -> str:
        safe_name = sanitize_filename(filename)
        dest = self.base_dir / f"{document_id}_{safe_name}"
        dest.write_bytes(data)
        return str(dest)

    def delete(self, stored_location: str) -> None:
        path = Path(stored_location)
        if path.exists() and path.is_file():
            path.unlink()
            logger.info("Deleted local PDF file: %s", path)

    def materialize_local_path(self, stored_location: str, target_dir: Path) -> Path:
        path = Path(stored_location)
        if not path.exists():
            raise FileNotFoundError(f"Stored PDF not found: {path}")
        return path


class S3DocumentStorage:
    """Stores original PDFs in S3-compatible object storage (production)."""

    def __init__(self, settings: Settings) -> None:
        if not settings.document_storage_bucket:
            raise RuntimeError("DOCUMENT_STORAGE_BUCKET is required when DOCUMENT_STORAGE_TYPE=s3.")
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError(
                "boto3 is required for S3 storage. Run: pip install boto3"
            ) from exc

        client_kwargs = {"region_name": settings.document_storage_region or "auto"}
        if settings.document_storage_endpoint_url:
            client_kwargs["endpoint_url"] = settings.document_storage_endpoint_url
        if settings.document_storage_access_key and settings.document_storage_secret_key:
            client_kwargs["aws_access_key_id"] = settings.document_storage_access_key
            client_kwargs["aws_secret_access_key"] = settings.document_storage_secret_key

        self.bucket = settings.document_storage_bucket
        self.client = boto3.client("s3", **client_kwargs)

    def save(self, document_id: str, filename: str, data: bytes) -> str:
        safe_name = sanitize_filename(filename)
        key = f"finbase-uploads/{document_id}_{safe_name}"
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType="application/pdf",
        )
        return f"s3://{self.bucket}/{key}"

    def delete(self, stored_location: str) -> None:
        prefix = f"s3://{self.bucket}/"
        if not stored_location.startswith(prefix):
            logger.warning("Unexpected S3 location format: %s", stored_location)
            return
        key = stored_location[len(prefix) :]
        self.client.delete_object(Bucket=self.bucket, Key=key)
        logger.info("Deleted S3 PDF object: %s", stored_location)

    def materialize_local_path(self, stored_location: str, target_dir: Path) -> Path:
        prefix = f"s3://{self.bucket}/"
        key = stored_location[len(prefix) :] if stored_location.startswith(prefix) else stored_location
        target_dir.mkdir(parents=True, exist_ok=True)
        local_path = target_dir / Path(key).name
        self.client.download_file(self.bucket, key, str(local_path))
        return local_path


def get_document_storage(settings: Settings | None = None) -> DocumentStorageBackend:
    """Return the configured persistent document storage backend."""
    cfg = settings or get_settings()
    if cfg.document_storage_type == "s3":
        return S3DocumentStorage(cfg)
    local_dir = Path(cfg.document_local_dir)
    if not local_dir.is_absolute():
        local_dir = PROJECT_ROOT / local_dir
    return LocalDocumentStorage(local_dir)
