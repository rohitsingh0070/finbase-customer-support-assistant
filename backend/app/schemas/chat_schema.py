"""Pydantic request and response schemas for the FinBase Chat API (Stage 9)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """Incoming payload for POST /api/chat."""

    question: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="Customer's natural-language question.",
        examples=["What are the available fixed deposit options?"],
    )
    conversation_id: str | None = Field(
        default=None,
        max_length=100,
        description="Optional conversation ID for follow-up questions.",
        examples=["session_001"],
    )

    @field_validator("question")
    @classmethod
    def validate_non_whitespace_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty or whitespace-only.")
        return cleaned

    @field_validator("conversation_id")
    @classmethod
    def validate_conversation_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not all(ch.isalnum() or ch in ("_", "-") for ch in cleaned):
            raise ValueError(
                "conversation_id may only contain letters, numbers, hyphens, and underscores."
            )
        return cleaned


class SourceReference(BaseModel):
    """Verified citation referencing a retrieved FinBase knowledge-base chunk."""

    document: str = Field(..., description="Original PDF filename.")
    section: str | None = Field(default=None, description="Detected section heading.")
    page: int = Field(..., ge=1, description="One-based page number.")
    chunk_id: str = Field(..., description="Deterministic chunk identifier.")


class ChatResponse(BaseModel):
    """Structured response returned by POST /api/chat."""

    conversation_id: str
    question: str
    answer: str
    sources: list[SourceReference] = Field(default_factory=list)
    grounded: bool
    status: Literal[
        "success",
        "insufficient_context",
        "no_relevant_results",
        "llm_error",
        "validation_error",
    ]


class ConversationMessage(BaseModel):
    """Single message stored in conversation memory."""

    role: Literal["user", "assistant"]
    content: str


class ConversationHistoryResponse(BaseModel):
    """Response payload for GET /api/chat/{conversation_id}/history."""

    conversation_id: str
    messages: list[ConversationMessage]
    message_count: int


class DeleteConversationResponse(BaseModel):
    """Response payload for DELETE /api/chat/{conversation_id}."""

    conversation_id: str
    status: Literal["deleted"]
    message: str


class DetailedHealthResponse(BaseModel):
    """Response payload for GET /api/health."""

    status: str
    application: str
    environment: str
    dependencies: dict[str, bool]


class ErrorResponse(BaseModel):
    """Consistent error payload returned on API failures."""

    status: Literal["error"] = "error"
    error_type: str
    message: str
