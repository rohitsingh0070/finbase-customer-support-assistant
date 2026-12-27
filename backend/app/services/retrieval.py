"""Semantic search and document retrieval service over ChromaDB (Stage 7)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .document_loader import EXPECTED_PDF_CATEGORIES
from .query_embedding import (
    QueryEmbeddingConfig,
    generate_query_embedding,
    load_query_embedding_config,
    validate_query,
)
from .vector_store import (
    DEFAULT_COLLECTION_NAME,
    DEFAULT_PERSIST_DIRECTORY,
    get_chroma_client,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / DEFAULT_PERSIST_DIRECTORY

# Allow callers to filter by either category slug or human-readable display name.
CATEGORY_DISPLAY_TO_SLUG: dict[str, str] = {
    "fixed deposits & wealth products": "fixed_deposits_wealth",
    "payments, upi & refund settlement": "payments_upi_refunds",
    "credit cards": "credit_cards",
    "savings accounts & banking operations": "savings_banking_operations",
    "personal loans": "personal_loans",
    "kyc, compliance & security": "kyc_compliance_security",
}
VALID_CATEGORY_SLUGS = set(EXPECTED_PDF_CATEGORIES.values())
VALID_SOURCE_FILES = set(EXPECTED_PDF_CATEGORIES.keys())
ALLOWED_FILTER_FIELDS = {"category", "source"}


class RetrievalConfig(BaseModel):
    """Centralized retrieval defaults and thresholds (tunable during evaluation)."""

    default_top_k: int = Field(default=5, ge=1, le=10)
    min_top_k: int = Field(default=1, ge=1)
    max_top_k: int = Field(default=10, ge=1)
    # Cosine distance in ChromaDB ranges from 0 (identical) to 2 (opposite).
    # similarity_score = 1 - distance. A max_distance of 0.70 corresponds to
    # similarity_score >= 0.30. Tune empirically using retrieval evaluation.
    max_distance: float = Field(default=0.70, ge=0.0, le=2.0)
    collection_name: str = Field(default=DEFAULT_COLLECTION_NAME)
    persist_directory: str = Field(default=str(DEFAULT_DB_PATH))


def _validate_top_k(top_k: int, config: RetrievalConfig) -> int:
    if isinstance(top_k, bool) or not isinstance(top_k, int):
        raise ValueError("top_k must be an integer.")
    if top_k < config.min_top_k or top_k > config.max_top_k:
        raise ValueError(
            f"top_k must be between {config.min_top_k} and {config.max_top_k} (got {top_k})."
        )
    return top_k


def _normalize_category_filter(value: str) -> str:
    cleaned = value.strip()
    if cleaned in VALID_CATEGORY_SLUGS:
        return cleaned
    mapped = CATEGORY_DISPLAY_TO_SLUG.get(cleaned.lower())
    if mapped:
        return mapped
    raise ValueError(
        f"Invalid category filter '{value}'. "
        f"Allowed categories: {sorted(VALID_CATEGORY_SLUGS)}."
    )


def _normalize_source_filter(value: str) -> str:
    cleaned = value.strip()
    if cleaned in VALID_SOURCE_FILES:
        return cleaned
    raise ValueError(
        f"Invalid source filter '{value}'. "
        f"Allowed sources: {sorted(VALID_SOURCE_FILES)}."
    )


def _build_chroma_where(filters: dict[str, str] | None) -> dict[str, Any] | None:
    """Validate and translate simple filters into ChromaDB ``where`` syntax."""
    if not filters:
        return None
    if not isinstance(filters, dict):
        raise ValueError("filters must be a dictionary.")

    clauses: list[dict[str, str]] = []
    for field, raw_val in filters.items():
        if field not in ALLOWED_FILTER_FIELDS:
            raise ValueError(
                f"Unsupported filter field '{field}'. Allowed: {sorted(ALLOWED_FILTER_FIELDS)}."
            )
        if not isinstance(raw_val, str) or not raw_val.strip():
            raise ValueError(f"Filter value for '{field}' must be a non-empty string.")
        if field == "category":
            clauses.append({"category": _normalize_category_filter(raw_val)})
        elif field == "source":
            clauses.append({"source": _normalize_source_filter(raw_val)})

    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


_CLIENT_CACHE: dict[str, Any] = {}


def clear_retrieval_cache() -> None:
    """Clear cached ChromaDB clients (useful in tests)."""
    _CLIENT_CACHE.clear()


def _get_existing_collection(config: RetrievalConfig) -> Any:
    """Open an existing persistent ChromaDB collection without recreating it.

    Reuses cached PersistentClient instances per directory to avoid repeated
    database initialization overhead on every query.
    """
    persist_path = Path(config.persist_directory).resolve()
    if not persist_path.exists():
        raise FileNotFoundError(
            f"ChromaDB directory not found at {persist_path}. "
            "Run Stage 6 (ingest_vector_store.py) first."
        )
    cache_key = str(persist_path)
    if cache_key not in _CLIENT_CACHE:
        _CLIENT_CACHE[cache_key] = get_chroma_client(persist_path)
    client = _CLIENT_CACHE[cache_key]
    try:
        return client.get_collection(name=config.collection_name)
    except Exception as exc:
        raise FileNotFoundError(
            f"ChromaDB collection '{config.collection_name}' not found at {persist_path}. "
            "Run Stage 6 (ingest_vector_store.py) first."
        ) from exc


def format_retrieval_results(
    query: str,
    raw_results: list[dict[str, Any]],
    status: str = "ok",
    rejected_count: int = 0,
    max_distance: float | None = None,
) -> dict[str, Any]:
    """Format retrieval hits into a consistent API-ready response dict."""
    formatted_items: list[dict[str, Any]] = []
    for item in raw_results:
        distance = float(item["distance"])
        similarity_score = round(1.0 - distance, 6)
        formatted_items.append(
            {
                "chunk_id": item["chunk_id"],
                "text": item["text"],
                "metadata": dict(item["metadata"]),
                "distance": round(distance, 6),
                "similarity_score": similarity_score,
            }
        )

    return {
        "query": query,
        "status": status,
        "results": formatted_items,
        "total_results": len(formatted_items),
        "rejected_by_threshold": rejected_count,
        "max_distance_threshold": max_distance,
        "score_interpretation": (
            "Cosine distance from ChromaDB (0.0 = identical, 2.0 = opposite). "
            "similarity_score = 1.0 - distance."
        ),
    }


def validate_retrieval_results(payload: dict[str, Any]) -> bool:
    """Validate structure and required fields of a formatted retrieval response."""
    required_top = {"query", "status", "results", "total_results"}
    if not isinstance(payload, dict) or not required_top.issubset(payload.keys()):
        return False
    if not isinstance(payload["results"], list):
        return False
    if payload["total_results"] != len(payload["results"]):
        return False
    for item in payload["results"]:
        if not {"chunk_id", "text", "metadata", "distance", "similarity_score"}.issubset(
            item.keys()
        ):
            return False
    return True


def retrieve_relevant_chunks(
    query: str,
    top_k: int | None = None,
    filters: dict[str, str] | None = None,
    config: RetrievalConfig | None = None,
    embedding_config: QueryEmbeddingConfig | None = None,
    model: Any | None = None,
    collection: Any | None = None,
) -> dict[str, Any]:
    """Retrieve the top-k semantically relevant chunks for a customer question."""
    cfg = config or RetrievalConfig()
    emb_cfg = embedding_config or load_query_embedding_config()

    clean_query = validate_query(query, max_length=emb_cfg.max_query_length)
    k = _validate_top_k(cfg.default_top_k if top_k is None else top_k, cfg)
    where_clause = _build_chroma_where(filters)

    active_collection = collection if collection is not None else _get_existing_collection(cfg)
    collection_count = active_collection.count()
    if collection_count == 0:
        return format_retrieval_results(
            clean_query,
            [],
            status="no_results",
            rejected_count=0,
            max_distance=cfg.max_distance,
        )

    effective_k = min(k, collection_count)
    query_vec = generate_query_embedding(clean_query, model=model, config=emb_cfg)

    query_kwargs: dict[str, Any] = {
        "query_embeddings": [query_vec],
        "n_results": effective_k,
        "include": ["documents", "metadatas", "distances"],
    }
    if where_clause is not None:
        query_kwargs["where"] = where_clause

    raw = active_collection.query(**query_kwargs)
    ids = (raw.get("ids") or [[]])[0]
    docs = (raw.get("documents") or [[]])[0]
    metas = (raw.get("metadatas") or [[]])[0]
    dists = (raw.get("distances") or [[]])[0]

    if not ids:
        return format_retrieval_results(
            clean_query,
            [],
            status="no_results",
            rejected_count=0,
            max_distance=cfg.max_distance,
        )

    accepted: list[dict[str, Any]] = []
    rejected = 0
    for cid, doc, meta, dist in zip(ids, docs, metas, dists):
        fdist = float(dist)
        if fdist <= cfg.max_distance:
            accepted.append(
                {
                    "chunk_id": cid,
                    "text": doc,
                    "metadata": meta,
                    "distance": fdist,
                }
            )
        else:
            rejected += 1

    status = "ok" if accepted else "below_threshold"
    return format_retrieval_results(
        clean_query,
        accepted,
        status=status,
        rejected_count=rejected,
        max_distance=cfg.max_distance,
    )


def search_by_category(
    query: str,
    category: str,
    top_k: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Convenience wrapper to search within a single document category."""
    return retrieve_relevant_chunks(
        query=query,
        top_k=top_k,
        filters={"category": category},
        **kwargs,
    )


def search_by_source(
    query: str,
    source: str,
    top_k: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Convenience wrapper to search within a single source PDF filename."""
    return retrieve_relevant_chunks(
        query=query,
        top_k=top_k,
        filters={"source": source},
        **kwargs,
    )


def evaluate_retrieval(
    test_cases: list[dict[str, Any]],
    report_path: Path | str | None = None,
    top_k: int = 5,
    config: RetrievalConfig | None = None,
    embedding_config: QueryEmbeddingConfig | None = None,
    model: Any | None = None,
    collection: Any | None = None,
) -> dict[str, Any]:
    """Evaluate semantic retrieval against a JSON test dataset."""
    cfg = config or RetrievalConfig()
    emb_cfg = embedding_config or load_query_embedding_config()
    active_collection = collection if collection is not None else _get_existing_collection(cfg)

    processed = 0
    failed = 0
    with_results = 0
    no_results = 0
    errors: list[dict[str, Any]] = []
    case_details: list[dict[str, Any]] = []

    source_match_hits = 0
    source_labeled_cases = 0

    precision_scores: list[float] = []
    recall_scores: list[float] = []
    reciprocal_ranks: list[float] = []

    no_result_expected = 0
    no_result_correct = 0

    for case in test_cases:
        question = case.get("query", "")
        expect_no_results = bool(case.get("expect_no_results", False))
        expected_source = case.get("expected_source")
        expected_chunk_ids = set(case.get("expected_chunk_ids") or [])

        try:
            response = retrieve_relevant_chunks(
                query=question,
                top_k=top_k,
                config=cfg,
                embedding_config=emb_cfg,
                model=model,
                collection=active_collection,
            )
            processed += 1
        except Exception as exc:
            failed += 1
            errors.append({"query": question, "error": str(exc)})
            continue

        hits = response["results"]
        if hits:
            with_results += 1
        else:
            no_results += 1

        detail: dict[str, Any] = {
            "id": case.get("id"),
            "query": question,
            "status": response["status"],
            "total_results": response["total_results"],
            "top_sources": [h["metadata"].get("source") for h in hits],
            "top_distances": [h["distance"] for h in hits],
        }

        if expect_no_results:
            no_result_expected += 1
            is_correct = len(hits) == 0
            if is_correct:
                no_result_correct += 1
            detail["no_result_handling_correct"] = is_correct
        else:
            if expected_source:
                source_labeled_cases += 1
                matched = any(h["metadata"].get("source") == expected_source for h in hits)
                if matched:
                    source_match_hits += 1
                detail["expected_source_matched"] = matched

            if expected_chunk_ids:
                retrieved_ids = [h["chunk_id"] for h in hits]
                relevant_retrieved = [cid for cid in retrieved_ids if cid in expected_chunk_ids]
                precision_scores.append(len(relevant_retrieved) / top_k)
                recall_scores.append(len(relevant_retrieved) / len(expected_chunk_ids))

                rr = 0.0
                for rank, cid in enumerate(retrieved_ids, start=1):
                    if cid in expected_chunk_ids:
                        rr = 1.0 / rank
                        break
                reciprocal_ranks.append(rr)
                detail["chunk_label_hit"] = bool(relevant_retrieved)

        case_details.append(detail)

    report: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_evaluation_questions": len(test_cases),
        "processed_questions": processed,
        "failed_questions": failed,
        "questions_with_relevant_results": with_results,
        "questions_with_no_relevant_results": no_results,
        "expected_source_match_rate": (
            round(source_match_hits / source_labeled_cases, 4)
            if source_labeled_cases
            else None
        ),
        "precision_at_k": (
            round(sum(precision_scores) / len(precision_scores), 4)
            if precision_scores
            else None
        ),
        "recall_at_k": (
            round(sum(recall_scores) / len(recall_scores), 4)
            if recall_scores
            else None
        ),
        "mrr": (
            round(sum(reciprocal_ranks) / len(reciprocal_ranks), 4)
            if reciprocal_ranks
            else None
        ),
        "no_result_accuracy": (
            round(no_result_correct / no_result_expected, 4)
            if no_result_expected
            else None
        ),
        "metrics_note": (
            "Precision@K, Recall@K, and MRR are computed only over cases with "
            "explicit expected_chunk_ids ground-truth labels."
        ),
        "configured_top_k": top_k,
        "relevance_max_distance": cfg.max_distance,
        "embedding_model": emb_cfg.model_name,
        "collection_name": cfg.collection_name,
        "errors": errors,
        "warnings": [],
        "case_results": case_details,
    }

    if report_path is not None:
        out = Path(report_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Saved retrieval evaluation report to %s", out)

    return report
