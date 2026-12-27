"""Persistent ChromaDB vector database service for FinBase RAG (Stage 6)."""

from __future__ import annotations

import json
import logging
import math
import time
from pathlib import Path
from typing import Any

import chromadb
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_PERSIST_DIRECTORY = "backend/vector_store/chroma_db"
DEFAULT_COLLECTION_NAME = "finbase_knowledge_base"
DEFAULT_DISTANCE_METRIC = "cosine"
DEFAULT_BATCH_SIZE = 100


class VectorStoreConfig(BaseModel):
    """Configurable ChromaDB persistence and ingestion settings."""

    persist_directory: str = Field(default=DEFAULT_PERSIST_DIRECTORY)
    collection_name: str = Field(default=DEFAULT_COLLECTION_NAME)
    distance_metric: str = Field(default=DEFAULT_DISTANCE_METRIC)
    batch_size: int = Field(default=DEFAULT_BATCH_SIZE, gt=0)


def get_chroma_client(
    persist_directory: Path | str = DEFAULT_PERSIST_DIRECTORY,
) -> Any:
    """Create and return a persistent ChromaDB client."""
    path = Path(persist_directory)
    path.mkdir(parents=True, exist_ok=True)
    logger.info("Initializing ChromaDB PersistentClient at %s", path)
    return chromadb.PersistentClient(path=str(path))


def get_or_create_collection(
    client: Any,
    collection_name: str = DEFAULT_COLLECTION_NAME,
    distance_metric: str = DEFAULT_DISTANCE_METRIC,
) -> Any:
    """Retrieve an existing ChromaDB collection or create one with the given metric."""
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": distance_metric},
    )


def delete_collection(
    client: Any,
    collection_name: str = DEFAULT_COLLECTION_NAME,
) -> bool:
    """Delete a collection if it exists. Returns True if deleted, False if absent."""
    try:
        client.delete_collection(name=collection_name)
        logger.info("Deleted collection '%s'.", collection_name)
        return True
    except Exception:
        logger.info("Collection '%s' did not exist (nothing to delete).", collection_name)
        return False


def sanitize_metadata(metadata: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Convert metadata values into ChromaDB-supported scalar types without data loss."""
    clean: dict[str, str | int | float | bool] = {}
    for key, value in metadata.items():
        if value is None:
            clean[key] = ""
        elif isinstance(value, (bool, int, float, str)):
            clean[key] = value
        elif isinstance(value, list):
            if all(isinstance(item, (int, float, str, bool)) for item in value):
                clean[key] = ",".join(str(item) for item in value)
            else:
                clean[key] = json.dumps(value, ensure_ascii=False)
        else:
            clean[key] = json.dumps(value, ensure_ascii=False)
    return clean


def load_embedding_records(
    file_path: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load Stage 5 embedding records from UTF-8 JSONL."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Embeddings JSONL file not found: {path}")

    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    content = path.read_text(encoding="utf-8")

    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            records.append(json.loads(stripped))
        except json.JSONDecodeError as exc:
            logger.error("Invalid JSON on line %d of %s: %s", line_number, path, exc)
            errors.append(
                {
                    "line_number": line_number,
                    "error_type": "invalid_jsonl",
                    "message": f"Invalid JSON on line {line_number}: {exc}",
                }
            )

    logger.info(
        "Loaded %d embedding record(s) from %s (%d parse error(s))",
        len(records),
        path,
        len(errors),
    )
    return records, errors


def load_model_info(file_path: Path | str) -> dict[str, Any]:
    """Load Stage 5 ``model_info.json`` metadata."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Model info file not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def validate_embedding_record(
    record: Any,
    expected_dimension: int | None = None,
) -> tuple[str, str, list[float], dict[str, str | int | float | bool]]:
    """Validate one Stage 5 record and return (id, document, embedding, metadata)."""
    if not isinstance(record, dict):
        raise ValueError("Record must be a JSON object.")

    chunk_id = record.get("chunk_id")
    if not isinstance(chunk_id, str) or not chunk_id.strip():
        raise ValueError("Record is missing a valid 'chunk_id'.")

    text = record.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"Record '{chunk_id}' has missing or empty 'text'.")

    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError(f"Record '{chunk_id}' is missing a valid 'metadata' dict.")

    raw_embedding = record.get("embedding")
    if not isinstance(raw_embedding, list) or not raw_embedding:
        raise ValueError(f"Record '{chunk_id}' has missing or empty 'embedding'.")

    vector: list[float] = []
    for idx, val in enumerate(raw_embedding):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(
                f"Record '{chunk_id}' embedding contains non-numeric value at index {idx}."
            )
        fval = float(val)
        if math.isnan(fval) or math.isinf(fval):
            raise ValueError(
                f"Record '{chunk_id}' embedding contains non-finite value ({fval}) at index {idx}."
            )
        vector.append(fval)

    if expected_dimension is not None and len(vector) != expected_dimension:
        raise ValueError(
            f"Record '{chunk_id}' embedding dimension mismatch: "
            f"expected {expected_dimension}, got {len(vector)}."
        )

    return chunk_id, text, vector, sanitize_metadata(metadata)


def add_embeddings_to_collection(
    records: list[dict[str, Any]],
    collection: Any,
    batch_size: int = DEFAULT_BATCH_SIZE,
    expected_dimension: int | None = None,
) -> dict[str, Any]:
    """Validate and upsert embedding records into ChromaDB in batches.

    Using ``upsert`` with deterministic chunk IDs prevents duplicate records
    when ingestion is executed repeatedly.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    existing_count = collection.count()
    seen_ids: set[str] = set()
    valid_items: list[tuple[str, str, list[float], dict[str, Any]]] = []
    failed_records: list[dict[str, Any]] = []
    duplicate_ids_handled = 0
    inferred_dim = expected_dimension

    for idx, record in enumerate(records, start=1):
        try:
            cid, doc, vec, meta = validate_embedding_record(
                record, expected_dimension=inferred_dim
            )
            if inferred_dim is None:
                inferred_dim = len(vec)
        except ValueError as exc:
            cid = record.get("chunk_id") if isinstance(record, dict) else None
            logger.error("Invalid record #%d (%s): %s", idx, cid, exc)
            failed_records.append(
                {
                    "record_index": idx,
                    "chunk_id": cid,
                    "error_type": "validation_error",
                    "message": str(exc),
                }
            )
            continue

        if cid in seen_ids:
            duplicate_ids_handled += 1
            logger.warning("Duplicate chunk_id '%s' in input; keeping latest.", cid)
            valid_items = [item for item in valid_items if item[0] != cid]
        seen_ids.add(cid)
        valid_items.append((cid, doc, vec, meta))

    inserted_count = 0
    for start in range(0, len(valid_items), batch_size):
        batch = valid_items[start : start + batch_size]
        ids = [item[0] for item in batch]
        docs = [item[1] for item in batch]
        vecs = [item[2] for item in batch]
        metas = [item[3] for item in batch]

        try:
            collection.upsert(
                ids=ids,
                documents=docs,
                embeddings=vecs,
                metadatas=metas,
            )
            inserted_count += len(batch)
        except Exception as exc:
            logger.error("Batch upsert failed for items %d..%d: %s", start + 1, start + len(batch), exc)
            for item in batch:
                failed_records.append(
                    {
                        "chunk_id": item[0],
                        "error_type": "upsert_error",
                        "message": str(exc),
                    }
                )

    final_count = collection.count()
    return {
        "existing_records_before": existing_count,
        "input_record_count": len(records),
        "unique_valid_count": len(valid_items),
        "upserted_count": inserted_count,
        "duplicate_ids_handled": duplicate_ids_handled,
        "final_collection_count": final_count,
        "embedding_dimension": inferred_dim or 0,
        "failed_records": failed_records,
    }


def rebuild_collection(
    records: list[dict[str, Any]],
    client: Any,
    configuration: VectorStoreConfig | None = None,
    expected_dimension: int | None = None,
) -> tuple[Any, dict[str, Any]]:
    """Explicitly delete and recreate the collection, then reinsert all records."""
    cfg = configuration or VectorStoreConfig()
    delete_collection(client, cfg.collection_name)
    collection = get_or_create_collection(
        client,
        collection_name=cfg.collection_name,
        distance_metric=cfg.distance_metric,
    )
    stats = add_embeddings_to_collection(
        records=records,
        collection=collection,
        batch_size=cfg.batch_size,
        expected_dimension=expected_dimension,
    )
    return collection, stats


def get_record_by_id(collection: Any, chunk_id: str) -> dict[str, Any] | None:
    """Fetch a single stored record (document, metadata, embedding) by chunk ID."""
    result = collection.get(
        ids=[chunk_id],
        include=["documents", "metadatas", "embeddings"],
    )
    if not result.get("ids"):
        return None
    emb_list = result.get("embeddings")
    embedding = emb_list[0] if emb_list is not None and len(emb_list) > 0 else None
    if embedding is not None and hasattr(embedding, "tolist"):
        embedding = embedding.tolist()
    return {
        "chunk_id": result["ids"][0],
        "text": result["documents"][0],
        "metadata": result["metadatas"][0],
        "embedding": embedding,
    }


def search_collection(
    collection: Any,
    query_embedding: list[float],
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Query the ChromaDB collection using a pre-generated query embedding."""
    if top_k <= 0:
        raise ValueError("top_k must be a positive integer.")
    if not query_embedding:
        raise ValueError("query_embedding must be non-empty.")

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    ids = (results.get("ids") or [[]])[0]
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]

    formatted: list[dict[str, Any]] = []
    for cid, doc, meta, dist in zip(ids, docs, metas, dists):
        formatted.append(
            {
                "chunk_id": cid,
                "text": doc,
                "metadata": meta,
                "distance": round(float(dist), 6),
                "similarity": round(float(1.0 - dist), 6),
            }
        )
    return formatted


def get_collection_stats(collection: Any) -> dict[str, Any]:
    """Return high-level inspection statistics for a ChromaDB collection."""
    count = collection.count()
    sample = collection.get(limit=min(5, count), include=["metadatas"]) if count else {"ids": [], "metadatas": []}
    sample_ids = sample.get("ids") or []
    sample_metas = sample.get("metadatas") or []
    sample_sources = sorted(
        {m.get("source") for m in sample_metas if isinstance(m, dict) and m.get("source")}
    )
    metadata_fields = sorted(
        {key for m in sample_metas if isinstance(m, dict) for key in m.keys()}
    )

    return {
        "collection_name": collection.name,
        "collection_count": count,
        "sample_chunk_ids": sample_ids,
        "sample_sources": sample_sources,
        "metadata_fields": metadata_fields,
    }


def generate_vector_store_report(
    report_path: Path | str,
    configuration: VectorStoreConfig,
    ingestion_stats: dict[str, Any],
    duration_seconds: float,
    sample_verification: dict[str, Any],
    load_errors: list[dict[str, Any]] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Persist ``vector_store_report.json`` summarizing ingestion and verification."""
    all_errors = (load_errors or []) + ingestion_stats.get("failed_records", [])
    report: dict[str, Any] = {
        "collection_name": configuration.collection_name,
        "persist_directory": configuration.persist_directory,
        "total_input_records": ingestion_stats.get("input_record_count", 0),
        "successfully_inserted_records": ingestion_stats.get("upserted_count", 0),
        "existing_records_before": ingestion_stats.get("existing_records_before", 0),
        "total_collection_count": ingestion_stats.get("final_collection_count", 0),
        "failed_record_count": len(ingestion_stats.get("failed_records", [])),
        "duplicate_ids_handled": ingestion_stats.get("duplicate_ids_handled", 0),
        "batch_size": configuration.batch_size,
        "embedding_dimension": ingestion_stats.get("embedding_dimension", 0),
        "distance_metric": configuration.distance_metric,
        "sample_retrieval_verification": sample_verification,
        "warnings": warnings or [],
        "errors": all_errors,
        "ingestion_duration_seconds": round(duration_seconds, 4),
    }

    out_file = Path(report_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    logger.info("Saved vector store report to %s", out_file)
    return report
