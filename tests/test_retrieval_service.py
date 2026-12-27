"""Unit and local integration tests for Stage 7 semantic search & retrieval."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.query_embedding import (  # noqa: E402
    QueryEmbeddingConfig,
    clear_model_cache,
    generate_query_embedding,
    load_query_embedding_model,
    validate_query,
    validate_query_embedding,
)
from backend.app.services.retrieval import (  # noqa: E402
    RetrievalConfig,
    evaluate_retrieval,
    retrieve_relevant_chunks,
    search_by_category,
    search_by_source,
    validate_retrieval_results,
)
from backend.app.services.vector_store import (  # noqa: E402
    add_embeddings_to_collection,
    get_chroma_client,
    get_or_create_collection,
)


class _FakeModel:
    def __init__(self, vec_map: dict[str, list[float]] | None = None) -> None:
        self.vec_map = vec_map or {}
        self.calls = 0

    def encode(self, text: str, normalize_embeddings: bool = True, convert_to_numpy: bool = True):
        self.calls += 1
        return self.vec_map.get(text, [1.0, 0.0, 0.0, 0.0])


def _setup_test_collection(tmp_path: Path):
    client = get_chroma_client(tmp_path / "chroma_ret_test")
    col = get_or_create_collection(client, "ret_test", "cosine")
    records = [
        {
            "chunk_id": "sample_1_c0000_aaa",
            "text": "Fixed deposit TDS threshold details.",
            "metadata": {"source": "sample_1.pdf", "category": "fixed_deposits_wealth", "page": 1},
            "embedding": [1.0, 0.0, 0.0, 0.0],
        },
        {
            "chunk_id": "sample_2_c0000_bbb",
            "text": "UPI dispute settlement timeline.",
            "metadata": {"source": "sample_2.pdf", "category": "payments_upi_refunds", "page": 2},
            "embedding": [0.0, 1.0, 0.0, 0.0],
        },
    ]
    add_embeddings_to_collection(records, col, expected_dimension=4)
    return col


def test_query_validation() -> None:
    assert validate_query("  Hello FinBase  ") == "Hello FinBase"
    with pytest.raises(ValueError, match="empty"):
        validate_query("")
    with pytest.raises(ValueError, match="empty"):
        validate_query("   \n\t  ")
    with pytest.raises(ValueError, match="string"):
        validate_query(123)
    with pytest.raises(ValueError, match="maximum"):
        validate_query("a" * 1001, max_length=1000)


def test_query_embedding_validation_and_model_reuse() -> None:
    clear_model_cache()
    fake = _FakeModel()
    with patch("backend.app.services.query_embedding.load_embedding_model", return_value=fake) as mock_load:
        m1 = load_query_embedding_model("dummy-model", "cpu")
        m2 = load_query_embedding_model("dummy-model", "cpu")
        assert m1 is m2
        mock_load.assert_called_once()

    cfg = QueryEmbeddingConfig(model_name="dummy-model", expected_dimension=4)
    vec = generate_query_embedding("test question", model=fake, config=cfg)
    assert len(vec) == 4
    with pytest.raises(ValueError, match="dimension mismatch"):
        validate_query_embedding([1.0, 2.0], expected_dimension=4)
    with pytest.raises(ValueError, match="non-finite"):
        validate_query_embedding([1.0, float("nan"), 0.0, 0.0], expected_dimension=4)
    clear_model_cache()


def test_retrieval_topk_filters_and_threshold(tmp_path: Path) -> None:
    col = _setup_test_collection(tmp_path)
    emb_cfg = QueryEmbeddingConfig(expected_dimension=4)
    ret_cfg = RetrievalConfig(max_distance=0.5)
    model = _FakeModel(
        {
            "fd question": [1.0, 0.0, 0.0, 0.0],
            "upi question": [0.0, 1.0, 0.0, 0.0],
            "unrelated question": [0.0, 0.0, 1.0, 0.0],
        }
    )

    res = retrieve_relevant_chunks(
        "fd question", top_k=2, config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col
    )
    assert validate_retrieval_results(res) is True
    assert res["status"] == "ok"
    assert res["results"][0]["chunk_id"] == "sample_1_c0000_aaa"
    assert res["results"][0]["similarity_score"] == pytest.approx(1.0 - res["results"][0]["distance"], abs=1e-5)
    # The orthogonal record has distance ~1.0 > 0.5 and should be rejected.
    assert res["total_results"] == 1
    assert res["rejected_by_threshold"] == 1

    # Category filter (accepts both slug and display label).
    cat_res = search_by_category(
        "upi question", "Payments, UPI & Refund Settlement", top_k=2,
        config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col,
    )
    assert cat_res["total_results"] == 1
    assert cat_res["results"][0]["metadata"]["source"] == "sample_2.pdf"

    # Source filter.
    src_res = search_by_source(
        "fd question", "sample_1.pdf", top_k=2,
        config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col,
    )
    assert src_res["total_results"] == 1
    assert src_res["results"][0]["metadata"]["page"] == 1

    # Below-threshold no-result handling.
    oos_res = retrieve_relevant_chunks(
        "unrelated question", top_k=2, config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col
    )
    assert oos_res["status"] == "below_threshold"
    assert oos_res["total_results"] == 0

    # Invalid top_k and invalid filter.
    with pytest.raises(ValueError, match="top_k"):
        retrieve_relevant_chunks("fd question", top_k=50, config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col)
    with pytest.raises(ValueError, match="Unsupported filter"):
        retrieve_relevant_chunks("fd question", filters={"unknown": "x"}, config=ret_cfg, embedding_config=emb_cfg, model=model, collection=col)


def test_empty_collection_and_evaluation_report(tmp_path: Path) -> None:
    client = get_chroma_client(tmp_path / "empty_db")
    empty_col = get_or_create_collection(client, "empty_col", "cosine")
    emb_cfg = QueryEmbeddingConfig(expected_dimension=4)
    ret_cfg = RetrievalConfig(max_distance=0.5)
    model = _FakeModel()

    empty_res = retrieve_relevant_chunks(
        "any question", top_k=3, config=ret_cfg, embedding_config=emb_cfg, model=model, collection=empty_col
    )
    assert empty_res["status"] == "no_results"
    assert empty_res["total_results"] == 0

    col = _setup_test_collection(tmp_path)
    cases = [
        {
            "id": "c1",
            "query": "fd",
            "expected_source": "sample_1.pdf",
            "expected_chunk_ids": ["sample_1_c0000_aaa"],
        },
        {
            "id": "c2",
            "query": "oos",
            "expect_no_results": True,
        },
    ]
    eval_model = _FakeModel({"fd": [1.0, 0.0, 0.0, 0.0], "oos": [0.0, 0.0, 1.0, 0.0]})
    report_path = tmp_path / "retrieval_report.json"
    report = evaluate_retrieval(
        cases, report_path=report_path, top_k=2, config=ret_cfg, embedding_config=emb_cfg, model=eval_model, collection=col
    )
    assert report_path.exists()
    loaded = json.loads(report_path.read_text(encoding="utf-8"))
    assert loaded["expected_source_match_rate"] == 1.0
    assert loaded["mrr"] == 1.0
    assert loaded["no_result_accuracy"] == 1.0
    assert report["failed_questions"] == 0
