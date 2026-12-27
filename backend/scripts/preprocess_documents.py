"""CLI script to clean and preprocess Stage 2 extracted PDF text (Stage 3).

Run from the project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\preprocess_documents.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.preprocessing import (  # noqa: E402
    generate_preprocessing_report,
    load_extracted_pages,
    preprocess_all_pages,
    save_processed_pages,
)

INPUT_JSONL_PATH = PROJECT_ROOT / "backend" / "extracted" / "extracted_pages.jsonl"
OUTPUT_DIR = PROJECT_ROOT / "backend" / "processed"
PROCESSED_JSONL_PATH = OUTPUT_DIR / "processed_pages.jsonl"
REPORT_JSON_PATH = OUTPUT_DIR / "preprocessing_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_summary(report: dict) -> None:
    print("\n=== FinBase Text Preprocessing Summary (Stage 3) ===")
    print(f"Input records           : {report['input_record_count']}")
    print(f"Processed records       : {report['processed_record_count']}")
    print(f"Empty pages             : {report['empty_page_count']}")
    print(f"Suspicious/warned pages : {report['records_with_warnings_count']}")
    print(f"Financial mismatches    : {report['financial_mismatch_count']}")
    print(f"Errors                  : {report['error_count']}")
    print(f"Output JSONL            : {PROCESSED_JSONL_PATH}")
    print(f"Output report           : {REPORT_JSON_PATH}")

    if report["per_document_stats"]:
        print("\nPer-document stats:")
        for filename, stats in report["per_document_stats"].items():
            print(
                f"  - {filename} ({stats['category']}): "
                f"{stats['page_count']} pages, "
                f"orig={stats['original_total_chars']} chars, "
                f"cleaned={stats['cleaned_total_chars']} chars, "
                f"{stats['empty_page_count']} empty, "
                f"{stats['warning_page_count']} warned"
            )

    if report["errors"]:
        print("\nErrors:")
        for err in report["errors"]:
            print(f"  - [{err['error_type']}] {err.get('source')}: {err['message']}")

    status = "COMPLETE" if report["error_count"] == 0 else "COMPLETE WITH ERRORS"
    print(f"\nStatus                  : {status}")


def main() -> int:
    _configure_logging()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        raw_records, load_errors = load_extracted_pages(INPUT_JSONL_PATH)
    except (FileNotFoundError, ValueError) as exc:
        logging.error("%s", exc)
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    processed_records, proc_errors = preprocess_all_pages(raw_records)
    all_errors = load_errors + proc_errors
    input_count = len(raw_records) + len(load_errors)

    save_processed_pages(processed_records, PROCESSED_JSONL_PATH)
    report = generate_preprocessing_report(
        records=processed_records,
        errors=all_errors,
        output_path=REPORT_JSON_PATH,
        input_record_count=input_count,
    )

    _print_summary(report)
    return 0 if report["error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
