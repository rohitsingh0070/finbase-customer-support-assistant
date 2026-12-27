"""FastAPI chat, conversation history, reset, and dependency health endpoints."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import check_database_health, get_db
from ..models import Conversation, Message, User
from ..schemas.auth_schema import ConversationListResponse, ConversationSummary
from ..schemas.chat_schema import (
    ChatRequest,
    ChatResponse,
    ConversationHistoryResponse,
    ConversationMessage,
    DeleteConversationResponse,
    DetailedHealthResponse,
    SourceReference,
)
from ..services.auth_service import get_current_user, verify_csrf
from ..services.conversation_memory import (
    create_conversation_id,
    resolve_follow_up_question,
)
from ..services.llm_service import LLMConfig
from ..services.rag_pipeline import generate_rag_answer
from ..services.vector_store import DEFAULT_PERSIST_DIRECTORY

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Chat & RAG"])

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CHROMA_DB_PATH = PROJECT_ROOT / DEFAULT_PERSIST_DIRECTORY


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _check_dependencies() -> dict[str, bool]:
    """Check high-level readiness without exposing secrets or internal paths."""
    llm_cfg = LLMConfig.from_env()
    db_status = check_database_health()
    vector_store_ready = (
        CHROMA_DB_PATH.exists() and any(CHROMA_DB_PATH.iterdir())
        if CHROMA_DB_PATH.exists()
        else False
    )
    return {
        "vector_store_available": vector_store_ready,
        "llm_configured": bool(llm_cfg.api_key),
        "database_configured": bool(db_status["configured"]),
        "database_connected": bool(db_status["connected"]),
    }


def _map_sources(rag_result: dict) -> list[SourceReference]:
    """Convert Stage 8 citation + retrieved metadata into SourceReference items."""
    retrieved_by_id = {
        item.get("chunk_id"): item
        for item in rag_result.get("retrieved_chunks", [])
    }
    sources: list[SourceReference] = []
    for cit in rag_result.get("citations", []):
        cid = cit.get("chunk_id", "")
        meta_item = retrieved_by_id.get(cid, {})
        page = cit.get("page")
        doc = cit.get("source")
        if not cid or not doc or not isinstance(page, int) or page < 1:
            continue
        sources.append(
            SourceReference(
                document=doc,
                section=meta_item.get("section"),
                page=page,
                chunk_id=cid,
            )
        )
    return sources


@router.get(
    "/health",
    response_model=DetailedHealthResponse,
    summary="Detailed API and dependency health check",
    tags=["Health"],
)
async def api_health_check() -> DetailedHealthResponse:
    """Report application health and whether core RAG/DB dependencies are ready."""
    settings = get_settings()
    deps = _check_dependencies()
    overall = (
        "healthy"
        if deps["vector_store_available"]
        and (not deps["database_configured"] or deps["database_connected"])
        else "degraded"
    )
    return DetailedHealthResponse(
        status=overall,
        application=settings.app_name,
        environment=settings.environment,
        dependencies=deps,
    )


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    summary="List recent conversations for the authenticated user",
)
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    rows = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(50)
        .all()
    )
    return ConversationListResponse(
        conversations=[ConversationSummary.model_validate(r) for r in rows],
        total=len(rows),
    )


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask the FinBase AI Customer Support Assistant",
)
def chat(
    payload: ChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse | JSONResponse:
    """Submit an authenticated customer question to the grounded RAG pipeline."""
    verify_csrf(request)
    settings = get_settings()

    if len(payload.question) > settings.max_question_length:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Question exceeds maximum length of {settings.max_question_length} characters.",
        )

    conversation: Conversation | None = None
    if payload.conversation_id:
        conversation = (
            db.query(Conversation)
            .filter(Conversation.id == payload.conversation_id)
            .first()
        )
        if conversation is not None and conversation.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this conversation.",
            )

    if conversation is None:
        conv_id = payload.conversation_id or create_conversation_id()
        title = payload.question.strip()[:80] or "New Conversation"
        conversation = Conversation(
            id=conv_id,
            user_id=current_user.id,
            title=title,
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    prior_rows = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    history = [{"role": m.role, "content": m.message_content} for m in prior_rows]
    effective_question = resolve_follow_up_question(payload.question, history)

    try:
        rag_result = generate_rag_answer(
            question=effective_question,
            top_k=settings.rag_top_k,
        )
    except Exception:
        logger.exception("Unexpected error during RAG chat execution.")
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "error_type": "internal_error",
                "message": "An unexpected error occurred while processing your question.",
            },
        )

    rag_status = rag_result.get("status", "llm_error")
    if rag_status == "validation_error":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "status": "error",
                "error_type": "validation_error",
                "message": rag_result.get("error", "Invalid question."),
            },
        )

    if rag_status == "llm_error":
        error_type = rag_result.get("error_type", "llm_error")
        http_status = (
            status.HTTP_429_TOO_MANY_REQUESTS
            if error_type == "rate_limit_error"
            else status.HTTP_503_SERVICE_UNAVAILABLE
            if error_type in ("missing_credentials", "timeout_error")
            else status.HTTP_502_BAD_GATEWAY
        )
        return JSONResponse(
            status_code=http_status,
            content={
                "status": "error",
                "error_type": error_type,
                "message": rag_result.get("error", "Unable to generate a response right now."),
            },
        )

    sources = _map_sources(rag_result)
    answer = rag_result.get("answer", "")
    grounded = bool(rag_result.get("grounded", False))

    db.add(
        Message(
            conversation_id=conversation.id,
            role="user",
            message_content=payload.question,
        )
    )
    db.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            message_content=answer,
        )
    )
    conversation.updated_at = _utcnow()
    db.commit()

    return ChatResponse(
        conversation_id=conversation.id,
        question=payload.question,
        answer=answer,
        sources=sources,
        grounded=grounded,
        status=rag_status,
    )


@router.get(
    "/chat/{conversation_id}/history",
    response_model=ConversationHistoryResponse,
    summary="Get stored messages for an owned conversation",
)
def get_conversation_history(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationHistoryResponse:
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    if conversation.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this conversation.",
        )
    rows = (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.asc())
        .all()
    )
    messages = [
        ConversationMessage(role=r.role, content=r.message_content) for r in rows
    ]
    return ConversationHistoryResponse(
        conversation_id=conversation_id,
        messages=messages,
        message_count=len(messages),
    )


@router.delete(
    "/chat/{conversation_id}",
    response_model=DeleteConversationResponse,
    summary="Delete an owned conversation and its messages",
)
def reset_conversation(
    conversation_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeleteConversationResponse:
    verify_csrf(request)
    conversation = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id)
        .first()
    )
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    if conversation.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this conversation.",
        )
    db.delete(conversation)
    db.commit()
    return DeleteConversationResponse(
        conversation_id=conversation_id,
        status="deleted",
        message="Conversation history has been cleared.",
    )
