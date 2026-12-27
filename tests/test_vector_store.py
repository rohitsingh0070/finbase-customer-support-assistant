"""Unit and persistent integration tests for Stage 6 ChromaDB vector store."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.vector_store import (  # noqa: E402
    VectorStoreConfig,
    add_embeddings_to_collection,
    generate_vector_store_report,
    get_chroma_client,
    get_collection_stats,
    get_or_create_collection,
    get_record_by_id,
    load_embedding_records,
    rebuild_collection,
    search_collection,
    validate_embedding_record,
)


def _sample_records() -> list[dict]:
    return [
        {
            "chunk_id": "sample_1_c0000_aaa",
            "text": "Minimum deposit ₹1,00,000 at 3.49% interest rate.",
            "metadata": {
                "source": "sample_1.pdf",
                "category": "fixed_deposits_wealth",
                "page": 1,
                "pages": [1],
                "chunk_index": 0,
                "section": "Section 1: Overview",
            },
            "embedding": [1.0, 0.0, 0.0, 0.0],
        },
        {
            "chunk_id": "sample_2_c0000_bbb",
            "text": "Refund settlement timeline is T+2 business days.",
            "metadata": {
                "source": "sample_2.pdf",
                "category": "payments_upi_refunds",
                "page": 2,
                "pages": [2, 3],
                "chunk_index": 0,
                "section": None,
            },
            "embedding": [0.0, 1.0, 0.0, 0.0],
        },
    ]


def test_persistent_client_upsert_idempotency_and_persistence(tmp_path: Path) -> None:
    db_dir = tmp_path / "chroma_test_db"
    records = _sample_records()

    client = get_chroma_client(db_dir)
    collection = get_or_create_collection(client, "test_collection", "cosine")
    assert collection.count() == 0

    first_stats = add_embeddings_to_collection(records, collection, batch_size=1, expected_dimension=4)
    assert first_stats["upserted_count"] == 2
    assert first_stats["final_collection_count"] == 2

    # Second run must NOT duplicate records.
    second_stats = add_embeddings_to_collection(records, collection, batch_size=2, expected_dimension=4)
    assert second_stats["existing_records_before"] == 2
    assert second_stats["final_collection_count"] == 2

    # Reinitialize client from disk to confirm persistence.
    client_reloaded = get_chroma_client(db_dir)
    col_reloaded = get_or_create_collection(client_reloaded, "test_collection", "cosine")
    assert col_reloaded.count() == 2

    stored = get_record_by_id(col_reloaded, "sample_1_c0000_aaa")
    assert stored is not None
    assert stored["text"] == records[0]["text"]
    assert stored["metadata"]["source"] == "sample_1.pdf"
    assert stored["metadata"]["pages"] == "1"
    assert len(stored["embedding"]) == 4

    # Basic vector search returns closest match first.
    hits = search_collection(col_reloaded, [0.99, 0.01, 0.0, 0.0], top_k=2)
    assert len(hits) == 2
    assert hits[0]["chunk_id"] == "sample_1_c0000_aaa"
    assert "similarity" in hits[0]


def test_explicit_rebuild_recreates_collection(tmp_path: Path) -> None:
    db_dir = tmp_path / "chroma_rebuild_db"
    cfg = VectorStoreConfig(
        persist_directory=str(db_dir),
        collection_name="rebuild_test",
        distance_metric="cosine",
        batch_size=2,
    )
    client = get_chroma_client(db_dir)
    col = get_or_create_collection(client, cfg.collection_name, cfg.distance_metric)
    add_embeddings_to_collection(_sample_records(), col, expected_dimension=4)
    assert col.count() == 2

    single = [_sample_records()[0]]
    rebuilt_col, stats = rebuild_collection(single, client, cfg, expected_dimension=4)
    assert rebuilt_col.count() == 1
    assert stats["final_collection_count"] == 1


def test_validation_rejects_bad_vectors_and_duplicates(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="dimension mismatch"):
        validate_embedding_record(_sample_records()[0], expected_dimension=8)

    bad_nan = dict(_sample_records()[0], embedding=[float("nan"), 0.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="non-finite"):
        validate_embedding_record(bad_nan, expected_dimension=4)

    bad_type = dict(_sample_records()[0], embedding=["x", 0.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="non-numeric"):
        validate_embedding_record(bad_type, expected_dimension=4)

    db_dir = tmp_path / "chroma_dup_db"
    client = get_chroma_client(db_dir)
    col = get_or_create_collection(client, "dup_test", "cosine")
    dup_records = [_sample_records()[0], _sample_records()[0]]
    stats = add_embeddings_to_collection(dup_records, col, expected_dimension=4)
    assert stats["duplicate_ids_handled"] == 1
    assert stats["final_collection_count"] == 1


def test_missing_file_invalid_jsonl_and_report(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_embedding_records(tmp_path / "nonexistent.jsonl")

    bad_jsonl = tmp_path / "bad.jsonl"
    bad_jsonl.write_text('{"ok": true}\n{invalid json}\n', encoding="utf-8")
    recs, errs = load_embedding_records(bad_jsonl)
    assert len(recs) == 1
    assert len(errs) == 1

    db_dir = tmp_path / "chroma_report_db"
    client = get_chroma_client(db_dir)
    col = get_or_create_collection(client, "report_test", "cosine")
    cfg = VectorStoreConfig(persist_directory=str(db_dir), collection_name="report_test")
    ing_stats = add_embeddings_to_collection(_sample_records(), col, expected_dimension=4)
    col_stats = get_collection_stats(col)
    assert col_stats["collection_count"] == 2
    assert "source" in col_stats["metadata_fields"]

    report_path = tmp_path / "vector_store_report.json"
    report = generate_vector_store_report(
        report_path=report_path,
        configuration=cfg,
        ingestion_stats=ing_stats,
        duration_seconds=0.12,
        sample_verification={"status": "passed"},
    )
    assert report_path.exists()
    assert json.loads(report_path.read_text(encoding="utf-8"))["total_collection_count"] == 2
    assert report["failed_record_count"] == 0
