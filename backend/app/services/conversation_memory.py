"""Lightweight in-memory conversation store and follow-up resolver (Stage 9).

Note: History is stored strictly in RAM and is cleared when the backend restarts.
Conversation history is used ONLY to resolve incomplete follow-up references —
never as a source of financial facts.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from threading import Lock
from uuid import uuid4

_FOLLOW_UP_PREFIXES = (
    "what about",
    "how about",
    "and what",
    "and how",
    "and for",
    "also ",
    "what if",
    "does it",
    "is it",
    "can it",
    "can they",
    "are they",
    "that ",
)
_PRONOUN_REF_RE = re.compile(r"\b(?:it|its|that|this|they|them|those|these)\b", re.IGNORECASE)


def create_conversation_id() -> str:
    """Generate a new unique conversation session identifier."""
    return f"session_{uuid4().hex[:12]}"


class ConversationMemory:
    """Bounded, thread-safe in-memory conversation history store."""

    def __init__(self, history_limit: int = 10, max_conversations: int = 200) -> None:
        self.history_limit = max(1, history_limit)
        self.max_conversations = max(1, max_conversations)
        self._store: OrderedDict[str, list[dict[str, str]]] = OrderedDict()
        self._lock = Lock()

    def get_history(self, conversation_id: str) -> list[dict[str, str]] | None:
        """Return a copy of stored messages, or ``None`` if unknown."""
        with self._lock:
            messages = self._store.get(conversation_id)
            if messages is None:
                return None
            return [dict(m) for m in messages]

    def has_conversation(self, conversation_id: str) -> bool:
        with self._lock:
            return conversation_id in self._store

    def add_exchange(
        self,
        conversation_id: str,
        question: str,
        answer: str,
    ) -> None:
        """Append a user/assistant exchange and enforce bounded memory limits."""
        with self._lock:
            if conversation_id in self._store:
                self._store.move_to_end(conversation_id)
            else:
                if len(self._store) >= self.max_conversations:
                    self._store.popitem(last=False)
                self._store[conversation_id] = []

            messages = self._store[conversation_id]
            messages.append({"role": "user", "content": question})
            messages.append({"role": "assistant", "content": answer})

            max_messages = self.history_limit * 2
            if len(messages) > max_messages:
                self._store[conversation_id] = messages[-max_messages:]

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation from memory. Returns True if it existed."""
        with self._lock:
            return self._store.pop(conversation_id, None) is not None

    def clear(self) -> None:
        """Remove all stored conversations (useful in tests)."""
        with self._lock:
            self._store.clear()


def resolve_follow_up_question(
    question: str,
    history: list[dict[str, str]] | None,
) -> str:
    """Expand short follow-up questions with the prior user question for retrieval.

    Uses only the previous *question* (never prior answers) so fresh retrieval
    remains the sole source of factual evidence.
    """
    if not history:
        return question

    prior_user_questions = [m["content"] for m in history if m.get("role") == "user"]
    if not prior_user_questions:
        return question

    lower = question.strip().lower()
    word_count = len(question.split())
    is_follow_up = lower.startswith(_FOLLOW_UP_PREFIXES) or (
        word_count <= 9 and bool(_PRONOUN_REF_RE.search(question))
    )
    if not is_follow_up:
        return question

    previous = prior_user_questions[-1].strip()
    return f"{previous} Follow-up question: {question.strip()}"


# Shared singleton memory store used by the chat router.
conversation_memory = ConversationMemory()
