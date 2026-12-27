"""Deterministic RAG evaluation helper and report generator (Stage 8 / Eval)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .llm_service import LLMConfig
from .rag_pipeline import generate_rag_answer

logger = logging.getLogger(__name__)


def evaluate_rag_pipeline(
    test_cases: list[dict[str, Any]],
    report_path: Path | str | None = None,
    top_k: int = 8,
    retriever_fn: Callable[..., dict[str, Any]] | None = None,
    llm_fn: Callable[..., dict[str, Any]] | None = None,
    mode: str = "live_gemini_and_deterministic_checks",
) -> dict[str, Any]:
    """Run RAG evaluation cases and compute only evidence-backed metrics."""
    llm_cfg = LLMConfig.from_env()
    processed = 0
    failed = 0
    grounded_count = 0
    insufficient_count = 0
    retrieval_failures = 0
    llm_failures = 0

    citation_total = 0
    citation_valid = 0
    source_expected = 0
    source_matched = 0
    insufficient_expected = 0
    insufficient_correct = 0
    faithful_checked = 0
    faithful_passed = 0
    inline_citation_unsupported_count = 0

    case_results: list[dict[str, Any]] = []

    for case in test_cases:
        question = case.get("query", "")
        expect_insufficient = bool(case.get("expect_insufficient_context", False))
        expected_source = case.get("expected_source")

        try:
            res = generate_rag_answer(
                question=question,
                top_k=top_k,
                retriever_fn=retriever_fn,
                llm_fn=llm_fn,
            )
            processed += 1
        except Exception as exc:
            failed += 1
            case_results.append({"id": case.get("id"), "error": str(exc)})
            continue

        status = res["status"]
        if status == "llm_error":
            llm_failures += 1
        elif status == "no_relevant_results" and not expect_insufficient:
            retrieval_failures += 1

        if res.get("grounded"):
            grounded_count += 1
        if status in ("insufficient_context", "no_relevant_results"):
            insufficient_count += 1

        # Deterministic citation validity: every returned citation must come from
        # a chunk_id or (source, page) actually present in the retrieved context.
        retrieved_chunk_ids = {
            c.get("chunk_id") for c in res.get("retrieved_chunks", []) if c.get("chunk_id")
        }
        retrieved_pages = {
            (c.get("source"), c.get("page"))
            for c in res.get("retrieved_chunks", [])
        }
        for cit in res.get("citations", []):
            citation_total += 1
            if (
                cit.get("chunk_id") in retrieved_chunk_ids
                or (cit.get("source"), cit.get("page")) in retrieved_pages
            ):
                citation_valid += 1

        unsupported_inline = res.get("unsupported_citations_detected") or []
        inline_citation_unsupported_count += len(unsupported_inline)
        unverified_values = res.get("unverified_financial_values") or []

        # Deterministic financial faithfulness: grounded answer has zero unverified numbers
        # and zero unsupported inline citations.
        if res.get("grounded"):
            faithful_checked += 1
            if not unverified_values and not unsupported_inline:
                faithful_passed += 1

        detail: dict[str, Any] = {
            "id": case.get("id"),
            "query": question,
            "status": status,
            "grounded": res.get("grounded", False),
            "model": res.get("model"),
            "citation_count": len(res.get("citations", [])),
            "unsupported_inline_citations": unsupported_inline,
            "unverified_financial_values": unverified_values,
            "retrieved_sources": sorted(
                {c.get("source") for c in res.get("retrieved_chunks", []) if c.get("source")}
            ),
        }
        if res.get("error_type"):
            detail["error_type"] = res["error_type"]
            detail["error_message"] = res.get("error")

        if expect_insufficient:
            insufficient_expected += 1
            ok = status in ("insufficient_context", "no_relevant_results")
            if ok:
                insufficient_correct += 1
            detail["abstention_correct"] = ok
            detail["insufficient_context_correct"] = ok
        elif expected_source:
            source_expected += 1
            matched = any(
                c.get("source") == expected_source for c in res.get("retrieved_chunks", [])
            )
            if matched:
                source_matched += 1
            detail["expected_source_matched"] = matched

        case_results.append(detail)

    report: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "model_name": llm_cfg.model_name,
        "configured_top_k": top_k,
        "total_evaluation_questions": len(test_cases),
        "processed_questions": processed,
        "failed_questions": failed,
        "grounded_response_count": grounded_count,
        "insufficient_context_response_count": insufficient_count,
        "answer_correctness": None,
        "answer_correctness_note": (
            "Requires manual/human ground-truth grading; not fabricated automatically."
        ),
        "faithfulness_rate": (
            round(faithful_passed / faithful_checked, 4) if faithful_checked else None
        ),
        "citation_validity_rate": (
            round(citation_valid / citation_total, 4) if citation_total else None
        ),
        "source_attribution_accuracy": (
            round(source_matched / source_expected, 4) if source_expected else None
        ),
        "insufficient_context_accuracy": (
            round(insufficient_correct / insufficient_expected, 4)
            if insufficient_expected
            else None
        ),
        "abstention_accuracy": (
            round(insufficient_correct / insufficient_expected, 4)
            if insufficient_expected
            else None
        ),
        "unsupported_inline_citation_count": inline_citation_unsupported_count,
        "retrieval_related_failures": retrieval_failures,
        "llm_related_failures": llm_failures,
        "evaluation_methodology": mode,
        "warnings_and_limitations": [
            "Automated deterministic checks verify source attribution, citation-to-context "
            "integrity, exact financial value presence, and abstention behavior.",
            "Semantic answer correctness and subtle phrasing accuracy require human review "
            "against the original six PDFs.",
        ],
        "case_results": case_results,
    }

    if report_path is not None:
        out = Path(report_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Saved RAG evaluation report to %s", out)

    return report
