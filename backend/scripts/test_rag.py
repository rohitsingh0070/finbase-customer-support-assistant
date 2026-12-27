"""CLI script to execute Stage 8 RAG questions and evaluation.

Single question (requires GEMINI_API_KEY in backend/.env):
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\test_rag.py --question "What is the TDS threshold?"

Evaluation:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\test_rag.py --evaluate
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.rag_evaluation import evaluate_rag_pipeline  # noqa: E402
from backend.app.services.rag_pipeline import generate_rag_answer  # noqa: E402

TEST_CASES_PATH = PROJECT_ROOT / "backend" / "evaluation" / "rag_test_cases.json"
REPORT_PATH = PROJECT_ROOT / "backend" / "evaluation" / "rag_evaluation_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_rag_result(result: dict) -> None:
    print("\n=== FinBase RAG Pipeline Result (Stage 8) ===")
    print(f"Question  : {result['question']}")
    print(f"Status    : {result['status']} | Grounded: {result['grounded']}")
    if result.get("model"):
        print(f"Model     : {result['model']}")
    print(f"\nAnswer:\n{result['answer']}")
    if result.get("error"):
        print(f"\nError     : {result['error']}")
    if result.get("citations"):
        print("\nCitations:")
        for cit in result["citations"]:
            print(f"  - {cit['formatted']} (chunk_id={cit['chunk_id']})")
    if result.get("retrieved_chunks"):
        print(f"\nRetrieved chunks ({len(result['retrieved_chunks'])}):")
        for c in result["retrieved_chunks"]:
            print(
                f"  - {c['chunk_id']} | {c['source']} p{c['page']} "
                f"| category={c['category']} | distance={c['distance']}"
            )


def _print_eval_summary(report: dict) -> None:
    print("\n=== FinBase RAG Evaluation Summary (Live) ===")
    print(f"Evaluated at (UTC)            : {report.get('evaluated_at_utc')}")
    print(f"Model                         : {report.get('model_name')}")
    print(f"Total questions               : {report['total_evaluation_questions']}")
    print(f"Processed / Failed            : {report['processed_questions']} / {report['failed_questions']}")
    print(f"Grounded responses            : {report['grounded_response_count']}")
    print(f"Insufficient-context responses: {report['insufficient_context_response_count']}")
    print(f"Faithfulness rate (auto)      : {report.get('faithfulness_rate')}")
    print(f"Citation validity rate        : {report['citation_validity_rate']}")
    print(f"Source attribution accuracy   : {report['source_attribution_accuracy']}")
    print(f"Abstention accuracy           : {report['insufficient_context_accuracy']}")
    print(f"Answer correctness (manual)   : {report.get('answer_correctness')}")
    print(f"Retrieval-related failures    : {report['retrieval_related_failures']}")
    print(f"LLM-related failures          : {report['llm_related_failures']}")
    print(f"Report saved to               : {REPORT_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run FinBase RAG pipeline or evaluation.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--question", type=str, help="Customer question to answer.")
    group.add_argument("--evaluate", action="store_true", help="Run evaluation dataset.")
    parser.add_argument("--top-k", type=int, default=5, help="Chunks to retrieve (1-10).")
    args = parser.parse_args()

    _configure_logging()

    try:
        if args.evaluate:
            cases = json.loads(TEST_CASES_PATH.read_text(encoding="utf-8"))
            report = evaluate_rag_pipeline(
                test_cases=cases,
                report_path=REPORT_PATH,
                top_k=args.top_k,
            )
            _print_eval_summary(report)
            return 0 if report["failed_questions"] == 0 else 1

        result = generate_rag_answer(question=args.question, top_k=args.top_k)
        _print_rag_result(result)
        return 0 if result["status"] != "llm_error" else 1
    except Exception as exc:
        logging.error("RAG execution failed: %s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
