"""Evaluation tests for answer formatting, grounding, financial values, and citations."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.prompts.rag_prompt import RAG_SYSTEM_INSTRUCTION, build_rag_prompt  # noqa: E402
from backend.app.services.rag_pipeline import (  # noqa: E402
    build_context,
    generate_rag_answer,
    validate_answer_quality,
)


def _fd_chunks() -> list[dict]:
    return [
        {
            "chunk_id": "sample_1_c0001_test",
            "text": (
                "Minimum deposit is ₹1,000 up to ₹50,00,000. "
                "7 days to 180 days: Regular 5.50%, Senior 6.00%. "
                "TDS is deducted at 10% above ₹40,000."
            ),
            "metadata": {
                "source": "sample_1.pdf",
                "page": 1,
                "page_start": 1,
                "page_end": 1,
                "category": "fixed_deposits_wealth",
            },
            "distance": 0.25,
            "similarity_score": 0.75,
        }
    ]


def test_prompt_enforces_direct_structured_single_page_citations() -> None:
    lower = RAG_SYSTEM_INSTRUCTION.lower()
    assert "start directly" in lower
    assert "markdown tables" in lower
    assert "one source and page per bracket" in lower
    assert "important limitations" in lower

    prompt = build_rag_prompt("FD options?", "context text")
    assert "### Customer Question" in prompt
    assert "no introductory filler" in prompt.lower()


def test_validate_answer_quality_detects_unverified_values_and_citations() -> None:
    _, included = build_context(_fd_chunks())

    clean = (
        "### Deposit Options\n"
        "- Range: ₹1,000 to ₹50,00,000 [Source: sample_1.pdf, Page 1].\n"
        "- Rate: 5.50% regular, 6.00% senior [Source: sample_1.pdf, Page 1]."
    )
    ok_res = validate_answer_quality(clean, included)
    assert ok_res["unsupported_citations"] == []
    assert ok_res["unverified_financial_values"] == []

    bad = (
        "Guaranteed rate is 9.99% up to ₹99,00,000 [Source: sample_9.pdf, Page 5]."
    )
    bad_res = validate_answer_quality(bad, included)
    assert bad_res["unsupported_citations"] == [{"source": "sample_9.pdf", "page": 5}]
    assert "9.99%" in bad_res["unverified_financial_values"]
    assert "₹99,00,000" in bad_res["unverified_financial_values"]


def test_rag_pipeline_flags_unverified_values_without_breaking_schema() -> None:
    res = generate_rag_answer(
        "What is the FD rate?",
        retriever_fn=lambda **kw: {"status": "ok", "results": _fd_chunks()},
        llm_fn=lambda **kw: {
            "status": "success",
            "text": "Rate is 8.88% [Source: sample_1.pdf, Page 1].",
            "model": "mock-gemini",
        },
    )
    assert res["status"] == "success"
    assert res["grounded"] is True
    assert "8.88%" in res["unverified_financial_values"]


def test_near_duplicate_dedup_preserves_all_source_and_page_metadata() -> None:
    overlapping = [
        {
            "chunk_id": "sample_3_c0010_a",
            "text": "Unpaid statement balances attract interest at 3.49% per month (effective 41.88% per annum).",
            "metadata": {"source": "sample_3.pdf", "page": 12, "page_start": 12, "page_end": 12, "category": "credit_cards"},
        },
        {
            "chunk_id": "sample_3_c0020_b",
            "text": "Unpaid statement balances attract interest at 3.49% per month (effective 41.88% per annum).",
            "metadata": {"source": "sample_3.pdf", "page": 2, "page_start": 2, "page_end": 2, "category": "credit_cards"},
        },
    ]

    context, included = build_context(overlapping)
    assert len(included) == 1
    assert "sample_3.pdf p.12" in context
    assert "sample_3.pdf p.2" in context

    from backend.app.services.rag_pipeline import build_grounded_citations
    citations = build_grounded_citations(included)
    pages = sorted(c["page"] for c in citations)
    assert pages == [2, 12]


def test_prompt_forbids_assuming_compounded_annual_rate() -> None:
    lower = RAG_SYSTEM_INSTRUCTION.lower()
    assert "compounded annual rate" in lower
    assert "3.49%" in RAG_SYSTEM_INSTRUCTION
    assert "41.88%" in RAG_SYSTEM_INSTRUCTION
    assert "inspect every chunk" in lower
