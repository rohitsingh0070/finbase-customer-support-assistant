"""Admin-only PDF upload, listing, inspection, and deletion routes."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import UploadedDocument, User
from ..schemas.auth_schema import DocumentListResponse, DocumentResponse
from ..services.auth_service import require_admin, verify_csrf
from ..services.document_ingestion_service import (
    delete_document_from_chroma,
    ingest_uploaded_pdf,
)
from ..services.document_storage import (
    get_document_storage,
    sanitize_filename,
    validate_pdf_bytes,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/documents", tags=["Admin Documents"])


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a PDF into the FinBase knowledge base (admin only)",
)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    category: str = Form("uploaded_knowledge_base"),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    verify_csrf(request)
    settings = get_settings()
    raw_bytes = await file.read()
    filename = file.filename or "document.pdf"

    try:
        validate_pdf_bytes(raw_bytes, filename, max_size_mb=settings.max_upload_size_mb)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    file_hash = hashlib.sha256(raw_bytes).hexdigest()
    existing = (
        db.query(UploadedDocument)
        .filter(UploadedDocument.file_sha256 == file_hash)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This PDF has already been uploaded as '{existing.original_filename}'.",
        )

    safe_name = sanitize_filename(filename)
    doc_record = UploadedDocument(
        uploaded_by=admin_user.id,
        original_filename=safe_name,
        stored_file_location="",
        file_size=len(raw_bytes),
        mime_type="application/pdf",
        file_sha256=file_hash,
        category=(category or "uploaded_knowledge_base").strip()[:80],
        processing_status="pending",
    )
    db.add(doc_record)
    db.commit()
    db.refresh(doc_record)

    storage = get_document_storage(settings)
    try:
        stored_location = storage.save(doc_record.id, safe_name, raw_bytes)
        doc_record.stored_file_location = stored_location
        db.commit()
    except Exception as exc:
        logger.exception("Failed to store uploaded PDF %s: %s", safe_name, exc)
        db.delete(doc_record)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save PDF to persistent storage.",
        ) from exc

    doc_record = ingest_uploaded_pdf(db, doc_record, storage)
    return DocumentResponse.model_validate(doc_record)


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List uploaded knowledge-base documents (admin only)",
)
def list_documents(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    rows = (
        db.query(UploadedDocument)
        .order_by(UploadedDocument.uploaded_at.desc())
        .all()
    )
    return DocumentListResponse(
        documents=[DocumentResponse.model_validate(row) for row in rows],
        total=len(rows),
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Get metadata and processing status for one uploaded document (admin only)",
)
def get_document(
    document_id: str,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    row = db.query(UploadedDocument).filter(UploadedDocument.id == document_id).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return DocumentResponse.model_validate(row)


@router.delete(
    "/{document_id}",
    summary="Delete a document from ChromaDB, persistent storage, and PostgreSQL (admin only)",
)
def delete_document(
    document_id: str,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    verify_csrf(request)
    row = db.query(UploadedDocument).filter(UploadedDocument.id == document_id).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    row.processing_status = "deleting"
    db.commit()

    errors: list[str] = []
    try:
        delete_document_from_chroma(row.chroma_document_id)
    except Exception as exc:
        logger.exception("Failed deleting ChromaDB chunks for %s: %s", document_id, exc)
        errors.append("vector_store")

    if row.stored_file_location:
        try:
            get_document_storage().delete(row.stored_file_location)
        except Exception as exc:
            logger.exception("Failed deleting stored PDF for %s: %s", document_id, exc)
            errors.append("file_storage")

    if errors:
        row.processing_status = "failed"
        row.processing_error = f"Partial deletion failure in: {', '.join(errors)}"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to completely remove document assets. Check server logs.",
        )

    db.delete(row)
    db.commit()
    return {"status": "deleted", "document_id": document_id, "message": "Document removed cleanly."}


@router.get(
    "/evaluation",
    summary="Return latest retrieval and RAG evaluation JSON reports (admin only)",
)
def get_evaluation_reports(admin_user: User = Depends(require_admin)) -> dict:
    """Read actual generated evaluation reports from disk (never hardcoded)."""
    eval_dir = Path(__file__).resolve().parent.parent.parent / "evaluation"
    retrieval_path = eval_dir / "retrieval_report.json"
    rag_path = eval_dir / "rag_evaluation_report.json"

    retrieval_report = (
        json.loads(retrieval_path.read_text(encoding="utf-8"))
        if retrieval_path.exists()
        else None
    )
    rag_report = (
        json.loads(rag_path.read_text(encoding="utf-8"))
        if rag_path.exists()
        else None
    )
    return {
        "retrieval_report": retrieval_report,
        "rag_report": rag_report,
    }
