"""Text embeddings generation service for FinBase RAG chunks (Stage 5)."""

from __future__ import annotations

import json
import logging
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_BATCH_SIZE = 32
DEFAULT_DEVICE = "cpu"
DEFAULT_NORMALIZE_EMBEDDINGS = True
REQUIRED_METADATA_FIELDS = ("source", "category", "page")


class EmbeddingConfig(BaseModel):
    """Configurable parameters for deterministic document embedding generation."""

    model_name: str = Field(default=DEFAULT_MODEL_NAME)
    batch_size: int = Field(default=DEFAULT_BATCH_SIZE, gt=0)
    device: str = Field(default=DEFAULT_DEVICE)
    normalize_embeddings: bool = Field(default=DEFAULT_NORMALIZE_EMBEDDINGS)
    output_dir: str = Field(default="backend/embeddings")


def load_embedding_model(
    model_name: str = DEFAULT_MODEL_NAME,
    device: str = DEFAULT_DEVICE,
) -> Any:
    """Load a SentenceTransformer model once for reusable embedding generation."""
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError(
            "sentence-transformers is not installed. Run: pip install sentence-transformers"
        ) from exc

    logger.info("Loading embedding model '%s' on device='%s'...", model_name, device)
    try:
        model = SentenceTransformer(model_name, device=device)
    except Exception as exc:
        raise RuntimeError(
            f"Failed to load embedding model '{model_name}' on '{device}': {exc}"
        ) from exc

    logger.info("Loaded embedding model '%s'.", model_name)
    return model


def _to_float_list(raw_vector: Any) -> list[float]:
    """Convert a numpy array, tensor, or sequence into a plain list of Python floats."""
    if hasattr(raw_vector, "tolist"):
        raw_vector = raw_vector.tolist()
    if not isinstance(raw_vector, (list, tuple)):
        raise ValueError(f"Expected vector sequence, got {type(raw_vector).__name__}.")
    result: list[float] = []
    for value in raw_vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"Embedding contains non-numeric value: {value!r} ({type(value).__name__})."
            )
        result.append(float(value))
    return result


def validate_embedding(
    embedding: Any,
    expected_dimension: int | None = None,
) -> list[float]:
    """Validate that an embedding is a non-empty list of finite numeric values."""
    vector = _to_float_list(embedding)
    if not vector:
        raise ValueError("Embedding vector is empty.")

    if expected_dimension is not None and len(vector) != expected_dimension:
        raise ValueError(
            f"Embedding dimension mismatch: expected {expected_dimension}, got {len(vector)}."
        )

    for idx, value in enumerate(vector):
        if math.isnan(value) or math.isinf(value):
            raise ValueError(
                f"Embedding contains non-finite value ({value}) at index {idx}."
            )

    return vector


def generate_embedding(
    text: str,
    model: Any,
    normalize_embeddings: bool = DEFAULT_NORMALIZE_EMBEDDINGS,
) -> list[float]:
    """Generate and validate a single embedding vector without modifying ``text``."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Cannot generate embedding for empty or non-string text.")

    raw = model.encode(
        text,
        normalize_embeddings=normalize_embeddings,
        convert_to_numpy=True,
    )
    return validate_embedding(raw)


def generate_embeddings(
    texts: list[str],
    model: Any,
    batch_size: int = DEFAULT_BATCH_SIZE,
    normalize_embeddings: bool = DEFAULT_NORMALIZE_EMBEDDINGS,
) -> list[list[float]]:
    """Generate and validate embeddings for a batch of texts in order."""
    if not texts:
        return []
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")

    raw_batch = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=normalize_embeddings,
        convert_to_numpy=True,
        show_progress_bar=False,
    )

    if len(raw_batch) != len(texts):
        raise ValueError(
            f"Model returned {len(raw_batch)} embedding(s) for {len(texts)} input text(s)."
        )

    validated: list[list[float]] = []
    expected_dim: int | None = None
    for idx, vec in enumerate(raw_batch):
        clean_vec = validate_embedding(vec, expected_dimension=expected_dim)
        if expected_dim is None:
            expected_dim = len(clean_vec)
        validated.append(clean_vec)

    return validated


def _validate_chunk_record(record: Any, index: int) -> tuple[str, str, dict[str, Any], list[str]]:
    """Validate one Stage 4 chunk record and return (chunk_id, text, metadata, warnings)."""
    if not isinstance(record, dict):
        raise ValueError(f"Chunk record #{index} must be a JSON object.")

    chunk_id = record.get("chunk_id")
    if not isinstance(chunk_id, str) or not chunk_id.strip():
        raise ValueError(f"Chunk record #{index} is missing a valid 'chunk_id'.")

    text = record.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"Chunk '{chunk_id}' has missing or empty 'text'.")

    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError(f"Chunk '{chunk_id}' is missing a valid 'metadata' dict.")

    warnings: list[str] = []
    missing = [key for key in REQUIRED_METADATA_FIELDS if key not in metadata]
    if missing:
        warnings.append(
            f"Chunk '{chunk_id}' is missing recommended metadata field(s): {missing}"
        )

    return chunk_id, text, metadata, warnings


def embed_chunks(
    chunks: list[dict[str, Any]],
    model: Any,
    configuration: EmbeddingConfig | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Embed valid Stage 4 chunks in batches while preserving order and exact text."""
    cfg = configuration or EmbeddingConfig()
    start_time = time.perf_counter()

    valid_items: list[tuple[str, str, dict[str, Any]]] = []
    failed_chunks: list[dict[str, Any]] = []
    metadata_warnings: list[str] = []
    invalid_vector_count = 0

    for idx, record in enumerate(chunks, start=1):
        try:
            chunk_id, text, metadata, warnings = _validate_chunk_record(record, idx)
            metadata_warnings.extend(warnings)
            valid_items.append((chunk_id, text, metadata))
        except ValueError as exc:
            cid = record.get("chunk_id") if isinstance(record, dict) else None
            logger.error("Skipping invalid chunk #%d (%s): %s", idx, cid, exc)
            failed_chunks.append(
                {
                    "chunk_id": cid,
                    "record_index": idx,
                    "error_type": "invalid_chunk",
                    "message": str(exc),
                }
            )

    embedded_records: list[dict[str, Any]] = []
    embedding_dimension: int | None = None

    for batch_start in range(0, len(valid_items), cfg.batch_size):
        batch = valid_items[batch_start : batch_start + cfg.batch_size]
        batch_texts = [item[1] for item in batch]

        try:
            batch_vectors = generate_embeddings(
                batch_texts,
                model=model,
                batch_size=cfg.batch_size,
                normalize_embeddings=cfg.normalize_embeddings,
            )
        except Exception as exc:
            logger.error(
                "Batch inference failed for items %d..%d: %s; falling back per-chunk.",
                batch_start + 1,
                batch_start + len(batch),
                exc,
            )
            for chunk_id, text, metadata in batch:
                try:
                    vec = generate_embedding(
                        text,
                        model=model,
                        normalize_embeddings=cfg.normalize_embeddings,
                    )
                    vec = validate_embedding(vec, expected_dimension=embedding_dimension)
                    if embedding_dimension is None:
                        embedding_dimension = len(vec)
                    embedded_records.append(
                        {
                            "chunk_id": chunk_id,
                            "text": text,
                            "metadata": metadata,
                            "embedding": vec,
                        }
                    )
                except Exception as item_exc:
                    if "non-finite" in str(item_exc).lower() or "non-numeric" in str(item_exc).lower() or "dimension" in str(item_exc).lower():
                        invalid_vector_count += 1
                    logger.error("Failed to embed chunk '%s': %s", chunk_id, item_exc)
                    failed_chunks.append(
                        {
                            "chunk_id": chunk_id,
                            "error_type": "embedding_error",
                            "message": str(item_exc),
                        }
                    )
            continue

        for (chunk_id, text, metadata), vec in zip(batch, batch_vectors):
            try:
                clean_vec = validate_embedding(vec, expected_dimension=embedding_dimension)
                if embedding_dimension is None:
                    embedding_dimension = len(clean_vec)
                embedded_records.append(
                    {
                        "chunk_id": chunk_id,
                        "text": text,
                        "metadata": metadata,
                        "embedding": clean_vec,
                    }
                )
            except ValueError as vec_exc:
                invalid_vector_count += 1
                failed_chunks.append(
                    {
                        "chunk_id": chunk_id,
                        "error_type": "invalid_vector",
                        "message": str(vec_exc),
                    }
                )

    total_time = time.perf_counter() - start_time
    stats = {
        "input_chunk_count": len(chunks),
        "embedded_chunk_count": len(embedded_records),
        "failed_chunks": failed_chunks,
        "invalid_vector_count": invalid_vector_count,
        "metadata_warnings": metadata_warnings,
        "embedding_dimension": embedding_dimension or 0,
        "total_processing_time_seconds": round(total_time, 4),
        "avg_time_per_chunk_seconds": (
            round(total_time / len(embedded_records), 6) if embedded_records else 0.0
        ),
        "config": cfg.model_dump(),
    }
    logger.info(
        "Embedded %d/%d chunk(s) (dim=%s) in %.2fs",
        len(embedded_records),
        len(chunks),
        embedding_dimension,
        total_time,
    )
    return embedded_records, stats


def load_chunks_jsonl(
    file_path: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load Stage 4 chunk records from UTF-8 JSONL."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Chunks JSONL file not found: {path}")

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

    logger.info("Loaded %d chunk(s) from %s (%d parse error(s))", len(records), path, len(errors))
    return records, errors


def save_embeddings(records: list[dict[str, Any]], output_path: Path | str) -> Path:
    """Save embedding records to UTF-8 JSONL (arrays of numbers, exact text preserved)."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    logger.info("Saved %d embedding record(s) to %s", len(records), out_file)
    return out_file


def generate_embedding_report(
    records: list[dict[str, Any]],
    report_path: Path | str,
    stats: dict[str, Any],
    load_errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate and persist ``embedding_report.json``."""
    cfg = stats.get("config", EmbeddingConfig().model_dump())
    per_doc: dict[str, int] = {}
    for rec in records:
        src = rec.get("metadata", {}).get("source", "unknown")
        per_doc[src] = per_doc.get(src, 0) + 1

    all_errors = (load_errors or []) + stats.get("failed_chunks", [])

    report: dict[str, Any] = {
        "total_input_chunks": stats.get("input_chunk_count", 0),
        "successfully_embedded_chunks": len(records),
        "failed_chunk_count": len(stats.get("failed_chunks", [])),
        "source_documents_count": len(per_doc),
        "embeddings_per_document": per_doc,
        "model_name": cfg["model_name"],
        "embedding_dimension": stats.get("embedding_dimension", 0),
        "batch_size": cfg["batch_size"],
        "device": cfg["device"],
        "normalize_embeddings": cfg["normalize_embeddings"],
        "avg_embedding_time_seconds": stats.get("avg_time_per_chunk_seconds", 0.0),
        "total_processing_time_seconds": stats.get("total_processing_time_seconds", 0.0),
        "invalid_or_non_finite_vectors": stats.get("invalid_vector_count", 0),
        "missing_metadata_warnings": stats.get("metadata_warnings", []),
        "errors_and_skipped": all_errors,
    }

    out_file = Path(report_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    logger.info("Saved embedding report to %s", out_file)
    return report


def save_model_info(
    output_path: Path | str,
    configuration: EmbeddingConfig,
    embedding_dimension: int,
) -> dict[str, Any]:
    """Generate and persist ``model_info.json`` describing model configuration."""
    st_version = "unknown"
    try:
        import sentence_transformers

        st_version = getattr(sentence_transformers, "__version__", "unknown")
    except ImportError:
        pass

    info: dict[str, Any] = {
        "model_name": configuration.model_name,
        "provider_library": "sentence-transformers",
        "library_version": st_version,
        "embedding_dimension": embedding_dimension,
        "intended_distance_metric": "cosine",
        "normalize_embeddings": configuration.normalize_embeddings,
        "batch_size": configuration.batch_size,
        "device": configuration.device,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Embeddings are stored in JSONL format only; no vector database "
            "has been created in Stage 5."
        ),
    }

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(info, handle, indent=2, ensure_ascii=False)
    logger.info("Saved model info to %s", out_file)
    return info
