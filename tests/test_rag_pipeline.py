"""Unit tests for Stage 8 RAG pipeline, prompt grounding, citations, and LLM service."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.prompts.rag_prompt import RAG_SYSTEM_INSTRUCTION, build_rag_prompt  # noqa: E402
from backend.app.services.llm_service import (  # noqa: E402
    LLMConfig,
    handle_llm_error,
    initialize_llm,
    validate_llm_response,
)
from backend.app.services.rag_evaluation import evaluate_rag_pipeline  # noqa: E402
from backend.app.services.rag_pipeline import (  # noqa: E402
    RAGConfig,
    build_context,
    generate_rag_answer,
    validate_inline_citations,
)


def _sample_retrieved() -> list[dict]:
    return [
        {
            "chunk_id": "sample_1_c0005_aaa",
            "text": "TDS is deducted at 10% if total interest exceeds ₹40,000 in a financial year.",
            "metadata": {
                "source": "sample_1.pdf",
                "page": 2,
                "page_start": 2,
                "page_end": 2,
                "category": "fixed_deposits_wealth",
                "section": "Section 3: TDS",
            },
            "distance": 0.25,
            "similarity_score": 0.75,
        },
        {
            "chunk_id": "sample_1_c0005_aaa",  # Duplicate to verify dedup
            "text": "TDS is deducted at 10% if total interest exceeds ₹40,000 in a financial year.",
            "metadata": {"source": "sample_1.pdf", "page": 2, "category": "fixed_deposits_wealth"},
            "distance": 0.25,
            "similarity_score": 0.75,
        },
    ]


def test_prompt_and_context_dedup_and_size_limit() -> None:
    context, included = build_context(_sample_retrieved(), max_context_chars=1000)
    assert len(included) == 1
    assert "₹40,000" in context
    assert "sample_1.pdf" in context

    prompt = build_rag_prompt("What is the TDS rate?", context)
    assert "What is the TDS rate?" in prompt
    assert "ONLY" in RAG_SYSTEM_INSTRUCTION


def test_citation_validation() -> None:
    _, included = build_context(_sample_retrieved())
    valid, unsupported = validate_inline_citations(
        "Rate is 10% [Source: sample_1.pdf, Page 2]. Bogus claim [Source: fake.pdf, Page 99].",
        included,
    )
    assert valid == [{"source": "sample_1.pdf", "page": 2}]
    assert unsupported == [{"source": "fake.pdf", "page": 99}]


def test_rag_pipeline_success_and_no_results_and_validation() -> None:
    # Validation error.
    bad = generate_rag_answer("   ")
    assert bad["status"] == "validation_error"
    assert bad["grounded"] is False

    # Empty retrieval skips LLM call entirely.
    llm_called = {"count": 0}

    def _never_llm(**kwargs):
        llm_called["count"] += 1
        return {"status": "success", "text": "should not be called"}

    empty_res = generate_rag_answer(
        "Weather in Mumbai?",
        retriever_fn=lambda **kw: {"status": "below_threshold", "results": []},
        llm_fn=_never_llm,
    )
    assert empty_res["status"] == "no_relevant_results"
    assert empty_res["grounded"] is False
    assert llm_called["count"] == 0

    # Grounded success response with citations.
    ok_res = generate_rag_answer(
        "What is the TDS threshold?",
        retriever_fn=lambda **kw: {"status": "ok", "results": _sample_retrieved()[:1]},
        llm_fn=lambda **kw: {
            "status": "success",
            "text": "TDS is deducted at 10% above ₹40,000 [Source: sample_1.pdf, Page 2].",
            "model": "mock-gemini",
        },
    )
    assert ok_res["status"] == "success"
    assert ok_res["grounded"] is True
    assert "₹40,000" in ok_res["answer"]
    assert ok_res["citations"][0]["source"] == "sample_1.pdf"
    assert ok_res["citations"][0]["page"] == 2

    # Insufficient context wording returned by LLM.
    insuff_res = generate_rag_answer(
        "What about Mars loans?",
        retriever_fn=lambda **kw: {"status": "ok", "results": _sample_retrieved()[:1]},
        llm_fn=lambda **kw: {
            "status": "success",
            "text": "The available FinBase documents do not provide enough information.",
            "model": "mock-gemini",
        },
    )
    assert insuff_res["status"] == "insufficient_context"
    assert insuff_res["grounded"] is False
    assert insuff_res["citations"] == []


def test_rag_pipeline_llm_error_handling() -> None:
    err_res = generate_rag_answer(
        "What is the TDS rate?",
        retriever_fn=lambda **kw: {"status": "ok", "results": _sample_retrieved()[:1]},
        llm_fn=lambda **kw: {
            "status": "llm_error",
            "error_type": "rate_limit_error",
            "message": "Rate limit exceeded.",
        },
    )
    assert err_res["status"] == "llm_error"
    assert err_res["grounded"] is False
    assert err_res["error_type"] == "rate_limit_error"


def test_llm_service_validation_and_error_sanitization() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        initialize_llm(LLMConfig(api_key=None))

    assert validate_llm_response("  Hello  ") == "Hello"
    with pytest.raises(ValueError, match="empty"):
        validate_llm_response(None)

    rate_err = handle_llm_error(RuntimeError("429 quota exceeded"))
    assert rate_err["error_type"] == "rate_limit_error"
    auth_err = handle_llm_error(RuntimeError("401 invalid api key SECRET_XYZ"))
    assert auth_err["error_type"] == "authentication_error"
    assert "SECRET_XYZ" not in auth_err["message"]


def test_rag_evaluation_report(tmp_path: Path) -> None:
    cases = [
        {"id": "c1", "query": "TDS threshold?", "expected_source": "sample_1.pdf"},
        {"id": "c2", "query": "Weather?", "expect_insufficient_context": True},
    ]

    def _mock_retriever(query: str, **kw):
        if "Weather" in query:
            return {"status": "below_threshold", "results": []}
        return {"status": "ok", "results": _sample_retrieved()[:1]}

    report_path = tmp_path / "rag_eval_report.json"
    report = evaluate_rag_pipeline(
        test_cases=cases,
        report_path=report_path,
        retriever_fn=_mock_retriever,
        llm_fn=lambda **kw: {
            "status": "success",
            "text": "TDS is 10% [Source: sample_1.pdf, Page 2].",
            "model": "mock-gemini",
        },
        mode="mocked_unit_eval",
    )
    assert report_path.exists()
    loaded = json.loads(report_path.read_text(encoding="utf-8"))
    assert loaded["grounded_response_count"] == 1
    assert loaded["insufficient_context_response_count"] == 1
    assert loaded["citation_validity_rate"] == 1.0
    assert loaded["source_attribution_accuracy"] == 1.0
    assert loaded["insufficient_context_accuracy"] == 1.0
    assert report["failed_questions"] == 0
