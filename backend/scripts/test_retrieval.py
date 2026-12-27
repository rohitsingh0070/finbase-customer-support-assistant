"""CLI script for semantic search queries and retrieval evaluation (Stage 7).

Run a single query from the project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\test_retrieval.py --query "What are the free ATM withdrawal limits?"

Run full evaluation:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\test_retrieval.py --evaluate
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

from backend.app.services.retrieval import (  # noqa: E402
    RetrievalConfig,
    evaluate_retrieval,
    retrieve_relevant_chunks,
)

TEST_CASES_PATH = PROJECT_ROOT / "backend" / "evaluation" / "retrieval_test_cases.json"
REPORT_PATH = PROJECT_ROOT / "backend" / "evaluation" / "retrieval_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_query_results(payload: dict) -> None:
    print("\n=== FinBase Semantic Retrieval Results (Stage 7) ===")
    print(f"Query          : {payload['query']}")
    print(f"Status         : {payload['status']}")
    print(f"Total results  : {payload['total_results']}")
    print(f"Rejected (>max): {payload['rejected_by_threshold']} (max_distance={payload['max_distance_threshold']})")
    print(f"Score note     : {payload['score_interpretation']}")

    if not payload["results"]:
        print("\nNo relevant chunks met the configured threshold.")
        return

    for idx, hit in enumerate(payload["results"], start=1):
        meta = hit["metadata"]
        print(
            f"\n[{idx}] chunk_id={hit['chunk_id']} | "
            f"source={meta.get('source')} | page={meta.get('page')} | "
            f"category={meta.get('category')} | "
            f"distance={hit['distance']} | similarity={hit['similarity_score']}"
        )
        snippet = hit["text"].replace("\n", " ")[:240]
        print(f"    {snippet}...")


def _print_eval_summary(report: dict) -> None:
    print("\n=== FinBase Retrieval Evaluation Summary (Stage 7) ===")
    print(f"Total questions            : {report['total_evaluation_questions']}")
    print(f"Processed / Failed         : {report['processed_questions']} / {report['failed_questions']}")
    print(f"With relevant results      : {report['questions_with_relevant_results']}")
    print(f"With no relevant results   : {report['questions_with_no_relevant_results']}")
    print(f"Expected source match rate : {report['expected_source_match_rate']}")
    print(f"Precision@{report['configured_top_k']}                : {report['precision_at_k']}")
    print(f"Recall@{report['configured_top_k']}                   : {report['recall_at_k']}")
    print(f"MRR                        : {report['mrr']}")
    print(f"No-result accuracy         : {report['no_result_accuracy']}")
    print(f"Max distance threshold     : {report['relevance_max_distance']}")
    print(f"Model / Collection         : {report['embedding_model']} / {report['collection_name']}")
    print(f"Report saved to            : {REPORT_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run semantic retrieval queries or evaluation over FinBase ChromaDB."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query", type=str, help="Natural-language question to search.")
    group.add_argument(
        "--evaluate",
        action="store_true",
        help="Run evaluation dataset and generate retrieval_report.json.",
    )
    parser.add_argument("--top-k", type=int, default=5, help="Number of results (1-10).")
    parser.add_argument("--category", type=str, default=None, help="Optional category filter.")
    parser.add_argument("--source", type=str, default=None, help="Optional source PDF filter.")
    parser.add_argument(
        "--max-distance",
        type=float,
        default=None,
        help="Optional cosine distance relevance threshold (0.0-2.0).",
    )
    args = parser.parse_args()

    _configure_logging()

    cfg_kwargs = {}
    if args.max_distance is not None:
        cfg_kwargs["max_distance"] = args.max_distance
    config = RetrievalConfig(**cfg_kwargs)

    try:
        if args.evaluate:
            cases = json.loads(TEST_CASES_PATH.read_text(encoding="utf-8"))
            report = evaluate_retrieval(
                test_cases=cases,
                report_path=REPORT_PATH,
                top_k=args.top_k,
                config=config,
            )
            _print_eval_summary(report)
            return 0 if report["failed_questions"] == 0 else 1

        filters: dict[str, str] = {}
        if args.category:
            filters["category"] = args.category
        if args.source:
            filters["source"] = args.source

        payload = retrieve_relevant_chunks(
            query=args.query,
            top_k=args.top_k,
            filters=filters or None,
            config=config,
        )
        _print_query_results(payload)
        return 0
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
