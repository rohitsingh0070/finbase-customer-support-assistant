"""RAG pipeline orchestration combining Stage 7 retrieval and Gemini generation (Stage 8)."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable

from pydantic import BaseModel, Field

from ..prompts.rag_prompt import RAG_SYSTEM_INSTRUCTION, build_rag_prompt
from .llm_service import LLMConfig, generate_response
from .query_embedding import DEFAULT_MAX_QUERY_LENGTH, validate_query
from .retrieval import RetrievalConfig, retrieve_relevant_chunks

logger = logging.getLogger(__name__)

# Matches inline citations emitted by the LLM: [Source: sample_1.pdf, Page 3]
_INLINE_CITATION_RE = re.compile(
    r"\[Source:\s*([^,\]]+?)\s*,\s*Page\s*(\d+(?:\s*-\s*\d+)?)\s*\]",
    re.IGNORECASE,
)

# Phrases indicating the LLM explicitly recognized insufficient context or abstained.
_INSUFFICIENT_MARKERS = (
    "do not provide enough information",
    "does not provide enough information",
    "insufficient information",
    "not contain enough information",
    "cannot find enough information",
    "do not cover",
    "does not cover",
    "not covered in",
    "cannot recommend",
    "do not provide investment advice",
    "cannot provide financial advice",
    "no information regarding",
    "not mentioned in the available",
)

# Financial tokens extracted for deterministic grounding checks against context.
_FINANCIAL_VALUE_RE = re.compile(
    r"(?:₹\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%|\bT\+\d+\b|\b\d{1,3}(?:,\d{2,3})+\b)"
)


def validate_answer_quality(
    answer_text: str,
    included_chunks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Deterministically verify inline citations and financial values against context."""
    valid_citations, unsupported_citations = validate_inline_citations(
        answer_text, included_chunks
    )
    context_text = "\n".join(str(c.get("text", "")) for c in included_chunks)
    context_tokens = {
        re.sub(r"\s+", "", tok) for tok in _FINANCIAL_VALUE_RE.findall(context_text)
    }

    unverified_values: list[str] = []
    seen_unverified: set[str] = set()
    for raw_tok in _FINANCIAL_VALUE_RE.findall(answer_text):
        normalized = re.sub(r"\s+", "", raw_tok)
        if normalized not in context_tokens and raw_tok not in seen_unverified:
            seen_unverified.add(raw_tok)
            unverified_values.append(raw_tok)

    return {
        "valid_inline_citations": valid_citations,
        "unsupported_citations": unsupported_citations,
        "unverified_financial_values": unverified_values,
    }


class RAGConfig(BaseModel):
    """Configurable context assembly and RAG runtime parameters."""

    default_top_k: int = Field(default=8, ge=1, le=10)
    # Conservative character budget (character count != token count; ~4 chars/token).
    max_context_chars: int = Field(default=6500, gt=200)
    max_query_length: int = Field(default=DEFAULT_MAX_QUERY_LENGTH, gt=0)
    near_duplicate_jaccard: float = Field(default=0.85, ge=0.5, le=1.0)


def _normalize_for_dedup(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9₹%]+", text.lower()))


def _is_near_duplicate(tokens_a: set[str], tokens_b: set[str], threshold: float) -> bool:
    if not tokens_a or not tokens_b:
        return False
    intersection = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return (intersection / union) >= threshold if union else False


def build_context(
    retrieved_chunks: list[dict[str, Any]],
    max_context_chars: int = 6500,
    near_duplicate_jaccard: float = 0.85,
) -> tuple[str, list[dict[str, Any]]]:
    """Deduplicate, aggregate, and assemble complete chunks into reference context.

    Exact ``chunk_id`` duplicates AND near-duplicate/repeated content chunks
    are merged while preserving ALL associated ``source`` and ``page`` metadata.
    Complete chunks are kept verbatim so financial values are never truncated.
    """
    seen_ids: set[str] = set()
    kept_entries: list[dict[str, Any]] = []
    seen_norm_texts: dict[str, int] = {}
    seen_token_sets: list[tuple[set[str], int]] = []

    for chunk in retrieved_chunks:
        cid = chunk.get("chunk_id")
        if not cid or cid in seen_ids:
            continue
        seen_ids.add(cid)

        raw_text = str(chunk.get("text", ""))
        norm = _normalize_for_dedup(raw_text)
        tokens = _token_set(raw_text)
        meta = chunk.get("metadata", {})
        src = meta.get("source", "unknown")
        page = meta.get("page", "?")

        # Exact normalized text match -> merge provenance into existing entry.
        if norm in seen_norm_texts:
            target = kept_entries[seen_norm_texts[norm]]
            pair = (src, page)
            if pair not in target["merged_sources"]:
                target["merged_sources"].append(pair)
            continue

        # Near-duplicate (overlapping/repeated policy template) -> merge provenance.
        merged_idx: int | None = None
        for existing_tokens, entry_idx in seen_token_sets:
            if _is_near_duplicate(tokens, existing_tokens, near_duplicate_jaccard):
                merged_idx = entry_idx
                break
        if merged_idx is not None:
            target = kept_entries[merged_idx]
            pair = (src, page)
            if pair not in target["merged_sources"]:
                target["merged_sources"].append(pair)
            continue

        entry_idx = len(kept_entries)
        kept_entries.append(
            {
                "chunk": chunk,
                "merged_sources": [(src, page)],
            }
        )
        seen_norm_texts[norm] = entry_idx
        seen_token_sets.append((tokens, entry_idx))

    # Group related evidence cleanly by (source, page) while preserving relative order.
    kept_entries.sort(
        key=lambda e: (
            str(e["chunk"].get("metadata", {}).get("source", "")),
            int(e["chunk"].get("metadata", {}).get("page", 0) or 0),
        )
    )

    included: list[dict[str, Any]] = []
    blocks: list[str] = []
    total_chars = 0

    for entry in kept_entries:
        chunk = entry["chunk"]
        cid = chunk.get("chunk_id")
        meta = chunk.get("metadata", {})
        category = meta.get("category", "unknown")
        section = meta.get("section") or ""
        section_part = f" | Section: {section}" if section else ""

        src_labels = ", ".join(
            f"{s} p.{p}" for s, p in entry["merged_sources"]
        )
        block = (
            f"[Sources: {src_labels} | Category: {category} | "
            f"Chunk ID: {cid}{section_part}]\n"
            f"{chunk.get('text', '')}"
        )

        separator_len = 2 if blocks else 0
        if blocks and (total_chars + separator_len + len(block) > max_context_chars):
            logger.info(
                "Context budget reached (%d/%d chars); stopping at %d chunk(s).",
                total_chars,
                max_context_chars,
                len(included),
            )
            break

        blocks.append(block)
        # Attach merged provenance list non-destructively for citation building.
        enriched = dict(chunk)
        enriched["_merged_sources"] = entry["merged_sources"]
        included.append(enriched)
        total_chars += separator_len + len(block)

    return "\n\n".join(blocks), included


def build_grounded_citations(included_chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Construct consolidated, verified citations from chunks included in context."""
    citations: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, int]] = set()

    for chunk in included_chunks:
        meta = chunk.get("metadata", {})
        merged = chunk.get("_merged_sources") or [(meta.get("source"), meta.get("page"))]
        for src, page in merged:
            if not src or not isinstance(page, int):
                continue
            key = (src, page)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            citations.append(
                {
                    "source": src,
                    "page": page,
                    "page_start": meta.get("page_start", page) if src == meta.get("source") else page,
                    "page_end": meta.get("page_end", page) if src == meta.get("source") else page,
                    "chunk_id": chunk.get("chunk_id"),
                    "formatted": f"[Source: {src}, Page {page}]",
                }
            )
    return citations


def validate_inline_citations(
    answer_text: str,
    included_chunks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Check inline ``[Source: file, Page N]`` citations emitted by the LLM.

    Returns ``(valid_citations, unsupported_citations)``.
    """
    allowed: set[tuple[str, int]] = set()
    for chunk in included_chunks:
        merged = chunk.get("_merged_sources")
        if merged:
            for src, page in merged:
                if src and isinstance(page, int):
                    allowed.add((str(src), page))
        meta = chunk.get("metadata", {})
        src = str(meta.get("source", ""))
        page_start = int(meta.get("page_start", meta.get("page", 0)))
        page_end = int(meta.get("page_end", meta.get("page", 0)))
        for p in range(page_start, page_end + 1):
            allowed.add((src, p))

    valid: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []

    for match in _INLINE_CITATION_RE.finditer(answer_text):
        src = match.group(1).strip()
        page_str = match.group(2).strip()
        try:
            page_num = int(page_str.split("-")[0].strip())
        except ValueError:
            unsupported.append({"source": src, "page": page_str})
            continue

        entry = {"source": src, "page": page_num}
        if (src, page_num) in allowed:
            valid.append(entry)
        else:
            unsupported.append(entry)

    return valid, unsupported


def _summarize_retrieved_chunks(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": c.get("chunk_id"),
            "source": c.get("metadata", {}).get("source"),
            "page": c.get("metadata", {}).get("page"),
            "category": c.get("metadata", {}).get("category"),
            "distance": c.get("distance"),
            "similarity_score": c.get("similarity_score"),
        }
        for c in chunks
    ]


def generate_rag_answer(
    question: str,
    top_k: int | None = None,
    filters: dict[str, str] | None = None,
    rag_config: RAGConfig | None = None,
    retrieval_config: RetrievalConfig | None = None,
    llm_config: LLMConfig | None = None,
    retriever_fn: Callable[..., dict[str, Any]] | None = None,
    llm_fn: Callable[..., dict[str, Any]] | None = None,
    llm_client: Any | None = None,
) -> dict[str, Any]:
    """Execute the full Stage 8 RAG pipeline and return a structured response."""
    cfg = rag_config or RAGConfig()
    k = cfg.default_top_k if top_k is None else top_k

    # Step 1: Validate customer question.
    try:
        clean_question = validate_query(question, max_length=cfg.max_query_length)
    except ValueError as exc:
        return {
            "question": question if isinstance(question, str) else "",
            "answer": "Please provide a valid, non-empty question within the length limit.",
            "citations": [],
            "retrieved_chunks": [],
            "status": "validation_error",
            "grounded": False,
            "error": str(exc),
        }

    # Step 2: Retrieve relevant chunks from ChromaDB.
    active_retriever = retriever_fn or retrieve_relevant_chunks
    try:
        retrieval_payload = active_retriever(
            query=clean_question,
            top_k=k,
            filters=filters,
            **({"config": retrieval_config} if retriever_fn is None and retrieval_config else {}),
        )
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        logger.error("Retrieval failed: %s", exc)
        return {
            "question": clean_question,
            "answer": "Unable to search the FinBase knowledge base right now.",
            "citations": [],
            "retrieved_chunks": [],
            "status": "no_relevant_results",
            "grounded": False,
            "error": str(exc),
        }

    retrieved = retrieval_payload.get("results", [])

    # Step 3: Refuse to call the LLM when no usable context exists.
    if not retrieved:
        return {
            "question": clean_question,
            "answer": (
                "The available FinBase documents do not provide enough information "
                "to answer this question."
            ),
            "citations": [],
            "retrieved_chunks": [],
            "status": "no_relevant_results",
            "grounded": False,
            "retrieval_status": retrieval_payload.get("status", "no_results"),
        }

    # Step 4: Build deduplicated, size-bounded context from complete chunks.
    context_text, included_chunks = build_context(
        retrieved,
        max_context_chars=cfg.max_context_chars,
        near_duplicate_jaccard=cfg.near_duplicate_jaccard,
    )
    if not included_chunks:
        return {
            "question": clean_question,
            "answer": (
                "The available FinBase documents do not provide enough information "
                "to answer this question."
            ),
            "citations": [],
            "retrieved_chunks": _summarize_retrieved_chunks(retrieved),
            "status": "insufficient_context",
            "grounded": False,
        }

    # Step 5: Build grounded prompt.
    prompt = build_rag_prompt(question=clean_question, context=context_text)

    # Step 6: Generate answer via isolated LLM service.
    active_llm = llm_fn or generate_response
    llm_result = active_llm(
        prompt=prompt,
        system_instruction=RAG_SYSTEM_INSTRUCTION,
        **({"client": llm_client, "config": llm_config} if llm_fn is None else {}),
    )

    if llm_result.get("status") != "success":
        return {
            "question": clean_question,
            "answer": "Unable to generate a response at this time.",
            "citations": [],
            "retrieved_chunks": _summarize_retrieved_chunks(included_chunks),
            "status": "llm_error",
            "grounded": False,
            "error": llm_result.get("message", "LLM generation failed."),
            "error_type": llm_result.get("error_type", "provider_error"),
        }

    answer_text: str = llm_result["text"]
    quality = validate_answer_quality(answer_text, included_chunks)
    unsupported_inline = quality["unsupported_citations"]
    unverified_values = quality["unverified_financial_values"]
    verified_citations = build_grounded_citations(included_chunks)

    if unsupported_inline:
        logger.warning("Unsupported inline citations detected: %s", unsupported_inline)
    if unverified_values:
        logger.warning("Unverified financial values detected in answer: %s", unverified_values)

    lower_answer = answer_text.lower()
    is_insufficient = any(marker in lower_answer for marker in _INSUFFICIENT_MARKERS)

    response: dict[str, Any] = {
        "question": clean_question,
        "answer": answer_text,
        "citations": [] if is_insufficient else verified_citations,
        "retrieved_chunks": _summarize_retrieved_chunks(included_chunks),
        "status": "insufficient_context" if is_insufficient else "success",
        "grounded": not is_insufficient and bool(included_chunks),
        "model": llm_result.get("model"),
    }
    if unsupported_inline:
        response["unsupported_citations_detected"] = unsupported_inline
    if unverified_values:
        response["unverified_financial_values"] = unverified_values
    return response
