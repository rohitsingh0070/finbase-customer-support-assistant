"""Query embedding generation service reusing Stage 5 model configuration (Stage 7)."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .embedding_service import (
    DEFAULT_DEVICE,
    DEFAULT_MODEL_NAME,
    DEFAULT_NORMALIZE_EMBEDDINGS,
    load_embedding_model,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_MODEL_INFO_PATH = PROJECT_ROOT / "backend" / "embeddings" / "model_info.json"
DEFAULT_MAX_QUERY_LENGTH = 1000

# Cached model instances keyed by (model_name, device) so each process loads once.
_MODEL_CACHE: dict[tuple[str, str], Any] = {}


class QueryEmbeddingConfig(BaseModel):
    """Runtime settings for query embedding generation aligned with Stage 5."""

    model_name: str = Field(default=DEFAULT_MODEL_NAME)
    device: str = Field(default=DEFAULT_DEVICE)
    normalize_embeddings: bool = Field(default=DEFAULT_NORMALIZE_EMBEDDINGS)
    expected_dimension: int = Field(default=384, gt=0)
    max_query_length: int = Field(default=DEFAULT_MAX_QUERY_LENGTH, gt=0)


def load_query_embedding_config(
    model_info_path: Path | str = DEFAULT_MODEL_INFO_PATH,
) -> QueryEmbeddingConfig:
    """Load query embedding settings from Stage 5 ``model_info.json``."""
    path = Path(model_info_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(
            f"Stage 5 model_info.json not found at {path}. "
            "Run Stage 5 (generate_embeddings.py) first."
        )

    info = json.loads(path.read_text(encoding="utf-8"))
    return QueryEmbeddingConfig(
        model_name=info.get("model_name", DEFAULT_MODEL_NAME),
        device=info.get("device", DEFAULT_DEVICE),
        normalize_embeddings=bool(
            info.get("normalize_embeddings", DEFAULT_NORMALIZE_EMBEDDINGS)
        ),
        expected_dimension=int(info["embedding_dimension"]),
    )


def validate_query(
    query: Any,
    max_length: int = DEFAULT_MAX_QUERY_LENGTH,
) -> str:
    """Validate and trim a customer query string (treated purely as data)."""
    if not isinstance(query, str):
        raise ValueError("Query must be a string.")
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Query cannot be empty or whitespace-only.")
    if len(cleaned) > max_length:
        raise ValueError(
            f"Query length ({len(cleaned)}) exceeds maximum allowed ({max_length})."
        )
    return cleaned


def validate_query_embedding(
    embedding: Any,
    expected_dimension: int | None = None,
) -> list[float]:
    """Validate that a query embedding contains finite numeric values of expected size."""
    if hasattr(embedding, "tolist"):
        embedding = embedding.tolist()
    if not isinstance(embedding, (list, tuple)) or len(embedding) == 0:
        raise ValueError("Query embedding must be a non-empty numeric sequence.")

    vector: list[float] = []
    for idx, val in enumerate(embedding):
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(
                f"Query embedding contains non-numeric value at index {idx}."
            )
        fval = float(val)
        if math.isnan(fval) or math.isinf(fval):
            raise ValueError(
                f"Query embedding contains non-finite value ({fval}) at index {idx}."
            )
        vector.append(fval)

    if expected_dimension is not None and len(vector) != expected_dimension:
        raise ValueError(
            f"Query embedding dimension mismatch: expected {expected_dimension}, "
            f"got {len(vector)}."
        )
    return vector


def load_query_embedding_model(
    model_name: str = DEFAULT_MODEL_NAME,
    device: str = DEFAULT_DEVICE,
) -> Any:
    """Load and cache the SentenceTransformer model used for Stage 5 embeddings."""
    cache_key = (model_name, device)
    if cache_key not in _MODEL_CACHE:
        _MODEL_CACHE[cache_key] = load_embedding_model(
            model_name=model_name,
            device=device,
        )
    return _MODEL_CACHE[cache_key]


def clear_model_cache() -> None:
    """Clear the cached query embedding models (useful in tests)."""
    _MODEL_CACHE.clear()


def generate_query_embedding(
    query: str,
    model: Any | None = None,
    config: QueryEmbeddingConfig | None = None,
) -> list[float]:
    """Validate ``query`` and return its normalized embedding vector."""
    cfg = config or load_query_embedding_config()
    validated_query = validate_query(query, max_length=cfg.max_query_length)

    active_model = model or load_query_embedding_model(
        model_name=cfg.model_name,
        device=cfg.device,
    )
    try:
        raw = active_model.encode(
            validated_query,
            normalize_embeddings=cfg.normalize_embeddings,
            convert_to_numpy=True,
        )
    except Exception as exc:
        raise RuntimeError(f"Failed to generate query embedding: {exc}") from exc

    return validate_query_embedding(raw, expected_dimension=cfg.expected_dimension)
