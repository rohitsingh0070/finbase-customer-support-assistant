"""Unit tests for Stage 5 embedding service (uses lightweight mock model)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.embedding_service import (  # noqa: E402
    EmbeddingConfig,
    embed_chunks,
    generate_embedding,
    generate_embedding_report,
    generate_embeddings,
    load_chunks_jsonl,
    load_embedding_model,
    save_embeddings,
    save_model_info,
    validate_embedding,
)


class _DummyModel:
    """Lightweight deterministic mock matching SentenceTransformer.encode API."""

    def __init__(self, dim: int = 4) -> None:
        self.dim = dim
        self.calls: list[int] = []

    def encode(
        self,
        inputs,
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        convert_to_numpy: bool = True,
        show_progress_bar: bool = False,
    ):
        if isinstance(inputs, str):
            self.calls.append(1)
            return [round((len(inputs) % 10) * 0.1 + i * 0.01, 6) for i in range(self.dim)]
        self.calls.append(len(inputs))
        return [
            [round((len(text) % 10) * 0.1 + i * 0.01, 6) for i in range(self.dim)]
            for text in inputs
        ]


def test_load_embedding_model_invokes_sentence_transformer() -> None:
    dummy = _DummyModel()
    with patch("sentence_transformers.SentenceTransformer", return_value=dummy) as mock_cls:
        model = load_embedding_model("sentence-transformers/all-MiniLM-L6-v2", device="cpu")
        mock_cls.assert_called_once_with(
            "sentence-transformers/all-MiniLM-L6-v2", device="cpu"
        )
        assert model is dummy


def test_generate_single_and_batch_embeddings() -> None:
    model = _DummyModel(dim=4)
    single = generate_embedding("Amount: ₹1,00,000 at 3.49%", model)
    assert len(single) == 4
    assert all(isinstance(v, float) for v in single)

    batch = generate_embeddings(["First chunk", "Second chunk"], model, batch_size=2)
    assert len(batch) == 2
    assert all(len(vec) == 4 for vec in batch)


def test_validate_embedding_rejects_nan_inf_and_non_numeric() -> None:
    assert validate_embedding([0.1, -0.2, 0.3], expected_dimension=3) == [0.1, -0.2, 0.3]

    with pytest.raises(ValueError, match="non-finite"):
        validate_embedding([0.1, float("nan"), 0.3])

    with pytest.raises(ValueError, match="non-finite"):
        validate_embedding([0.1, float("inf"), 0.3])

    with pytest.raises(ValueError, match="non-numeric"):
        validate_embedding([0.1, "bad", 0.3])

    with pytest.raises(ValueError, match="dimension mismatch"):
        validate_embedding([0.1, 0.2], expected_dimension=4)


def test_embed_chunks_preserves_ids_text_metadata_and_handles_invalid() -> None:
    model = _DummyModel(dim=4)
    chunks = [
        {
            "chunk_id": "sample_1_c0000_aaa",
            "text": "Deposit ₹1,00,000 at 3.49% with 18% GST and T+2 business days.",
            "metadata": {
                "source": "sample_1.pdf",
                "category": "fixed_deposits_wealth",
                "page": 1,
                "chunk_index": 0,
            },
        },
        {
            "chunk_id": "",
            "text": "Missing ID chunk",
            "metadata": {"source": "bad.pdf", "category": "bad", "page": 1},
        },
    ]
    cfg = EmbeddingConfig(batch_size=2)
    embedded, stats = embed_chunks(chunks, model=model, configuration=cfg)

    assert len(embedded) == 1
    rec = embedded[0]
    assert rec["chunk_id"] == "sample_1_c0000_aaa"
    assert rec["text"] == chunks[0]["text"]
    assert rec["metadata"] == chunks[0]["metadata"]
    assert len(rec["embedding"]) == 4
    assert stats["embedding_dimension"] == 4
    assert len(stats["failed_chunks"]) == 1


def test_empty_input_and_missing_file_handling(tmp_path: Path) -> None:
    embedded, stats = embed_chunks([], model=_DummyModel())
    assert embedded == []
    assert stats["embedded_chunk_count"] == 0

    with pytest.raises(FileNotFoundError):
        load_chunks_jsonl(tmp_path / "missing_chunks.jsonl")


def test_save_jsonl_report_and_model_info(tmp_path: Path) -> None:
    model = _DummyModel(dim=4)
    chunks = [
        {
            "chunk_id": "sample_1_c0000_111",
            "text": "Synthetic text preserving ₹50,000 and 7.5%.",
            "metadata": {"source": "sample_1.pdf", "category": "cat_a", "page": 1},
        }
    ]
    cfg = EmbeddingConfig(batch_size=32, device="cpu", output_dir=str(tmp_path))
    embedded, stats = embed_chunks(chunks, model=model, configuration=cfg)

    jsonl_path = tmp_path / "embeddings.jsonl"
    report_path = tmp_path / "embedding_report.json"
    info_path = tmp_path / "model_info.json"

    save_embeddings(embedded, jsonl_path)
    report = generate_embedding_report(embedded, report_path, stats)
    info = save_model_info(info_path, cfg, embedding_dimension=4)

    raw = jsonl_path.read_text(encoding="utf-8")
    assert "₹50,000" in raw
    parsed = json.loads(raw.strip())
    assert isinstance(parsed["embedding"], list)
    assert all(isinstance(x, (int, float)) for x in parsed["embedding"])

    assert report["successfully_embedded_chunks"] == 1
    assert report["embedding_dimension"] == 4
    assert info["model_name"] == cfg.model_name
    assert info["intended_distance_metric"] == "cosine"
    assert info_path.exists()
