"""Protected Admin Dashboard APIs: overview, users, conversations, eval & health."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import check_database_health, get_db
from ..models import Conversation, Message, UploadedDocument, User
from ..services.auth_service import require_admin, verify_csrf
from ..services.evaluation_jobs import (
    RAG_REPORT_PATH,
    RETRIEVAL_REPORT_PATH,
    get_job_status,
    get_latest_job,
    start_evaluation_job,
)
from ..services.llm_service import LLMConfig, initialize_llm
from ..services.vector_store import DEFAULT_COLLECTION_NAME, DEFAULT_PERSIST_DIRECTORY, get_chroma_client

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["Admin Dashboard"])

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CHROMA_DB_PATH = PROJECT_ROOT / DEFAULT_PERSIST_DIRECTORY


class UserUpdateRequest(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


def _read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists() or not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse %s: %s", path.name, exc)
        return None


def _check_chroma_status() -> dict[str, Any]:
    if not CHROMA_DB_PATH.exists():
        return {"available": False, "collection": DEFAULT_COLLECTION_NAME, "chunk_count": 0}
    try:
        client = get_chroma_client(CHROMA_DB_PATH)
        col = client.get_collection(name=DEFAULT_COLLECTION_NAME)
        return {"available": True, "collection": DEFAULT_COLLECTION_NAME, "chunk_count": col.count()}
    except Exception:
        return {"available": False, "collection": DEFAULT_COLLECTION_NAME, "chunk_count": 0}


def _check_storage_status() -> dict[str, Any]:
    settings = get_settings()
    if settings.document_storage_type == "s3":
        return {
            "type": "s3",
            "available": bool(settings.document_storage_bucket),
        }
    local_dir = Path(settings.document_local_dir)
    if not local_dir.is_absolute():
        local_dir = PROJECT_ROOT / local_dir
    try:
        local_dir.mkdir(parents=True, exist_ok=True)
        return {"type": "local", "available": local_dir.exists() and local_dir.is_dir()}
    except Exception:
        return {"type": "local", "available": False}


def _detect_eval_warning(rag_report: dict[str, Any] | None) -> str | None:
    if rag_report is None:
        return "Live RAG evaluation required — report file not found."
    if rag_report.get("llm_related_failures", 0) > 0:
        return "Live RAG evaluation required — latest report contains LLM/credential failures."
    for case in rag_report.get("case_results") or []:
        if case.get("error_type") == "missing_credentials":
            return "Live RAG evaluation required — missing Gemini credentials in report."
    return None


@router.get("/overview", summary="Admin overview metrics (real database & service stats)")
def get_admin_overview(
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total_users = db.query(func.count(User.id)).scalar() or 0
    active_users = db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0
    total_conversations = db.query(func.count(Conversation.id)).scalar() or 0
    total_docs = db.query(func.count(UploadedDocument.id)).scalar() or 0
    completed_docs = (
        db.query(func.count(UploadedDocument.id))
        .filter(UploadedDocument.processing_status == "completed")
        .scalar()
        or 0
    )
    failed_docs = (
        db.query(func.count(UploadedDocument.id))
        .filter(UploadedDocument.processing_status == "failed")
        .scalar()
        or 0
    )

    rag_report = _read_json_if_exists(RAG_REPORT_PATH)
    db_health = check_database_health()
    chroma = _check_chroma_status()
    llm_cfg = LLMConfig.from_env()

    return {
        "stats": {
            "total_users": total_users,
            "active_users": active_users,
            "total_conversations": total_conversations,
            "total_documents": total_docs,
            "completed_documents": completed_docs,
            "failed_documents": failed_docs,
            "indexed_chunks": chroma["chunk_count"],
        },
        "last_evaluation_at_utc": rag_report.get("evaluated_at_utc") if rag_report else None,
        "health": {
            "backend_api": True,
            "database_connected": bool(db_health["connected"]),
            "chromadb_available": bool(chroma["available"]),
            "gemini_configured": bool(llm_cfg.api_key),
            "gemini_model": llm_cfg.model_name,
        },
    }


@router.get("/users", summary="List registered users with search, filter, and pagination")
def list_users(
    search: str | None = Query(default=None, max_length=100),
    role: Literal["user", "admin"] | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = db.query(User)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.filter(or_(User.full_name.ilike(like), User.email.ilike(like)))
    if role is not None:
        query = query.filter(User.role == role)
    if is_active is not None:
        query = query.filter(User.is_active.is_(is_active))

    total = query.count()
    rows = (
        query.order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "users": [
            {
                "id": u.id,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat(),
            }
            for u in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.patch("/users/{user_id}", summary="Update a user's role or active status (admin only)")
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    request: Request,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    verify_csrf(request)
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == admin_user.id:
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot deactivate your own admin account.",
            )
        if payload.role == "user":
            admin_count = (
                db.query(func.count(User.id))
                .filter(User.role == "admin", User.is_active.is_(True))
                .scalar()
                or 0
            )
            if admin_count <= 1:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot remove the last active administrator role.",
                )

    if payload.role is not None:
        target.role = payload.role
    if payload.is_active is not None:
        target.is_active = payload.is_active

    db.commit()
    db.refresh(target)
    logger.info(
        "Admin %s updated user %s (role=%s, is_active=%s)",
        admin_user.id,
        target.id,
        target.role,
        target.is_active,
    )
    return {
        "id": target.id,
        "full_name": target.full_name,
        "email": target.email,
        "role": target.role,
        "is_active": target.is_active,
        "created_at": target.created_at.isoformat(),
    }


@router.get("/conversations", summary="List conversations across users (paginated, admin only)")
def list_all_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    total = db.query(func.count(Conversation.id)).scalar() or 0
    rows = (
        db.query(
            Conversation,
            User.full_name,
            func.count(Message.id).label("message_count"),
        )
        .join(User, Conversation.user_id == User.id)
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .group_by(Conversation.id, User.full_name)
        .order_by(Conversation.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "conversations": [
            {
                "id": conv.id,
                "user_name": full_name,
                "title": conv.title,
                "message_count": msg_count,
                "created_at": conv.created_at.isoformat(),
                "updated_at": conv.updated_at.isoformat(),
            }
            for conv, full_name, msg_count in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/evaluation/summary", summary="Combined evaluation summary and status warnings")
def evaluation_summary(admin_user: User = Depends(require_admin)) -> dict[str, Any]:
    ret = _read_json_if_exists(RETRIEVAL_REPORT_PATH)
    rag = _read_json_if_exists(RAG_REPORT_PATH)
    return {
        "retrieval": ret,
        "rag": rag,
        "warning": _detect_eval_warning(rag),
        "latest_job": get_latest_job(),
    }


@router.get("/evaluation/retrieval", summary="Latest retrieval_report.json")
def evaluation_retrieval(admin_user: User = Depends(require_admin)) -> dict[str, Any]:
    data = _read_json_if_exists(RETRIEVAL_REPORT_PATH)
    if data is None:
        raise HTTPException(status_code=404, detail="Retrieval evaluation report not found.")
    return data


@router.get("/evaluation/rag", summary="Latest rag_evaluation_report.json")
def evaluation_rag(admin_user: User = Depends(require_admin)) -> dict[str, Any]:
    data = _read_json_if_exists(RAG_REPORT_PATH)
    if data is None:
        raise HTTPException(status_code=404, detail="RAG evaluation report not found.")
    return data


@router.post(
    "/evaluation/run",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger live retrieval and RAG evaluation in the background (admin only)",
)
def run_evaluation(
    request: Request,
    top_k: int = Query(default=8, ge=1, le=10),
    admin_user: User = Depends(require_admin),
) -> dict[str, Any]:
    verify_csrf(request)
    try:
        job = start_evaluation_job(top_k=top_k)
        logger.info("Admin %s triggered evaluation job %s", admin_user.id, job["job_id"])
        return job
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/evaluation/status/{job_id}",
    summary="Check status of a running or finished evaluation job",
)
def evaluation_job_status(
    job_id: str,
    admin_user: User = Depends(require_admin),
) -> dict[str, Any]:
    job = get_job_status(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Evaluation job not found.")
    return job


@router.get("/system/health", summary="Comprehensive system health check (admin only)")
def system_health(
    verify_gemini: bool = Query(default=False),
    admin_user: User = Depends(require_admin),
) -> dict[str, Any]:
    db_health = check_database_health()
    chroma = _check_chroma_status()
    storage = _check_storage_status()
    llm_cfg = LLMConfig.from_env()
    rag_report = _read_json_if_exists(RAG_REPORT_PATH)

    gemini_status: dict[str, Any] = {
        "configured": bool(llm_cfg.api_key),
        "model": llm_cfg.model_name,
        "reachable": None,
    }
    if verify_gemini and llm_cfg.api_key:
        try:
            client, cfg = initialize_llm(llm_cfg)
            from google.genai import types

            client.models.generate_content(
                model=cfg.model_name,
                contents="OK",
                config=types.GenerateContentConfig(max_output_tokens=5, temperature=0.0),
            )
            gemini_status["reachable"] = True
        except Exception as exc:
            logger.warning("Gemini live ping failed: %s", type(exc).__name__)
            gemini_status["reachable"] = False

    return {
        "fastapi": {"status": "healthy"},
        "postgresql": db_health,
        "chromadb": chroma,
        "storage": storage,
        "gemini": gemini_status,
        "last_evaluation_at_utc": rag_report.get("evaluated_at_utc") if rag_report else None,
        "last_evaluation_warning": _detect_eval_warning(rag_report),
    }
