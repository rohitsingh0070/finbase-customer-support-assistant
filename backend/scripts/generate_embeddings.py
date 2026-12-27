"""CLI script to generate vector embeddings for Stage 4 chunks (Stage 5).

Run from the project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\generate_embeddings.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.embedding_service import (  # noqa: E402
    EmbeddingConfig,
    embed_chunks,
    generate_embedding_report,
    load_chunks_jsonl,
    load_embedding_model,
    save_embeddings,
    save_model_info,
)

INPUT_CHUNKS_PATH = PROJECT_ROOT / "backend" / "chunks" / "chunks.jsonl"
OUTPUT_DIR = PROJECT_ROOT / "backend" / "embeddings"
EMBEDDINGS_JSONL_PATH = OUTPUT_DIR / "embeddings.jsonl"
REPORT_JSON_PATH = OUTPUT_DIR / "embedding_report.json"
MODEL_INFO_JSON_PATH = OUTPUT_DIR / "model_info.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_summary(report: dict) -> None:
    print("\n=== FinBase Embeddings Generation Summary (Stage 5) ===")
    print(f"Model                  : {report['model_name']}")
    print(f"Embedding dimension    : {report['embedding_dimension']}")
    print(f"Batch size / device    : {report['batch_size']} / {report['device']}")
    print(f"Normalize embeddings   : {report['normalize_embeddings']}")
    print(f"Input chunks           : {report['total_input_chunks']}")
    print(f"Embedded successfully  : {report['successfully_embedded_chunks']}")
    print(f"Failed chunks          : {report['failed_chunk_count']}")
    print(f"Invalid/non-finite     : {report['invalid_or_non_finite_vectors']}")
    print(f"Total time (s)         : {report['total_processing_time_seconds']}")
    print(f"Avg time / chunk (s)   : {report['avg_embedding_time_seconds']}")
    print(f"Output JSONL           : {EMBEDDINGS_JSONL_PATH}")
    print(f"Output report          : {REPORT_JSON_PATH}")
    print(f"Model info             : {MODEL_INFO_JSON_PATH}")

    if report["embeddings_per_document"]:
        print("\nEmbeddings per document:")
        for doc, count in report["embeddings_per_document"].items():
            print(f"  - {doc}: {count}")

    status = "COMPLETE" if not report["errors_and_skipped"] else "COMPLETE WITH ERRORS"
    print(f"\nStatus                 : {status}")


def main() -> int:
    _configure_logging()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        chunks, load_errors = load_chunks_jsonl(INPUT_CHUNKS_PATH)
    except FileNotFoundError as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    config = EmbeddingConfig(output_dir=str(OUTPUT_DIR))
    try:
        model = load_embedding_model(model_name=config.model_name, device=config.device)
    except RuntimeError as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    embedded_records, stats = embed_chunks(chunks, model=model, configuration=config)
    save_embeddings(embedded_records, EMBEDDINGS_JSONL_PATH)
    report = generate_embedding_report(
        records=embedded_records,
        report_path=REPORT_JSON_PATH,
        stats=stats,
        load_errors=load_errors,
    )
    save_model_info(
        output_path=MODEL_INFO_JSON_PATH,
        configuration=config,
        embedding_dimension=stats["embedding_dimension"],
    )

    _print_summary(report)
    return 0 if not report["errors_and_skipped"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
