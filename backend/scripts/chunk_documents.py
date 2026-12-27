"""CLI script to chunk Stage 3 processed pages and attach metadata (Stage 4).

Run from the project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\chunk_documents.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.chunking import (  # noqa: E402
    ChunkingConfig,
    chunk_document_pages,
    generate_chunking_report,
    load_processed_pages,
    save_chunks,
)

INPUT_JSONL_PATH = PROJECT_ROOT / "backend" / "processed" / "processed_pages.jsonl"
OUTPUT_DIR = PROJECT_ROOT / "backend" / "chunks"
CHUNKS_JSONL_PATH = OUTPUT_DIR / "chunks.jsonl"
REPORT_JSON_PATH = OUTPUT_DIR / "chunking_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_summary(report: dict) -> None:
    cfg = report["configuration"]
    print("\n=== FinBase Document Chunking Summary (Stage 4) ===")
    print(f"Input pages processed  : {report['total_input_pages']}")
    print(f"Source documents       : {report['source_documents_processed']}")
    print(f"Total chunks generated : {report['total_chunks']}")
    print(
        f"Chunk config           : size={cfg['chunk_size']}, "
        f"overlap={cfg['chunk_overlap']}, min={cfg['min_chunk_size']}, "
        f"max={cfg['max_chunk_size']}"
    )
    print(
        f"Chunk lengths (chars)  : avg={report['average_chunk_length']}, "
        f"min={report['min_chunk_length']}, max={report['max_chunk_length']}"
    )
    print(f"Empty input pages      : {report['empty_input_pages']}")
    print(f"Small chunks (<min)    : {report['unusually_small_chunks']}")
    print(f"Oversized (>max)       : {report['chunks_exceeding_max_size']}")
    print(f"Warnings               : {report['warning_count']}")
    print(f"Errors                 : {report['error_count']}")
    print(f"Output JSONL           : {CHUNKS_JSONL_PATH}")
    print(f"Output report          : {REPORT_JSON_PATH}")

    if report["chunks_per_document"]:
        print("\nChunks per document:")
        for doc, count in report["chunks_per_document"].items():
            print(f"  - {doc}: {count}")

    status = "COMPLETE" if report["error_count"] == 0 else "COMPLETE WITH ERRORS"
    print(f"\nStatus                 : {status}")


def main() -> int:
    _configure_logging()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        records, load_errors = load_processed_pages(INPUT_JSONL_PATH)
    except (FileNotFoundError, ValueError) as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    config = ChunkingConfig()
    chunks, stats = chunk_document_pages(records, configuration=config)
    save_chunks(chunks, CHUNKS_JSONL_PATH)
    report = generate_chunking_report(
        chunks=chunks,
        report_path=REPORT_JSON_PATH,
        stats=stats,
        load_errors=load_errors,
    )

    _print_summary(report)
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
