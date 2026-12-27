"""CLI script to extract text from the six FinBase knowledge-base PDFs (Stage 2).

Run from the project root:
    .\\backend\\venv\\Scripts\\python.exe backend\\scripts\\extract_pdfs.py
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# Resolve project root so imports work when invoked directly from the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.document_loader import (  # noqa: E402
    EXPECTED_PDF_CATEGORIES,
    generate_extraction_report,
    load_all_pdfs,
    save_extracted_pages,
)

DATA_DIR = PROJECT_ROOT / "backend" / "data"
OUTPUT_DIR = PROJECT_ROOT / "backend" / "extracted"
EXTRACTED_JSONL_PATH = OUTPUT_DIR / "extracted_pages.jsonl"
REPORT_JSON_PATH = OUTPUT_DIR / "extraction_report.json"


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def _print_summary(report: dict) -> None:
    print("\n=== FinBase PDF Extraction Summary (Stage 2) ===")
    print(
        f"PDFs processed      : {report['processed_pdf_count']} / {report['expected_pdf_count']}"
    )
    print(f"Total pages         : {report['total_pages']}")
    print(f"Pages with text     : {report['pages_with_text']}")
    print(f"Empty pages         : {report['empty_page_count']}")
    print(f"Short pages (<50ch) : {report['short_page_count']}")
    print(f"Table warnings      : {report['table_warning_count']}")
    print(f"Errors / missing    : {len(report['errors'])}")
    print(f"Output JSONL        : {EXTRACTED_JSONL_PATH}")
    print(f"Output report       : {REPORT_JSON_PATH}")

    if report["per_document_stats"]:
        print("\nPer-document stats:")
        for filename, stats in report["per_document_stats"].items():
            print(
                f"  - {filename} ({stats['category']}): "
                f"{stats['page_count']} pages, {stats['total_chars']} chars, "
                f"{stats['empty_page_count']} empty, {stats['short_page_count']} short"
            )

    if report["errors"]:
        print("\nErrors / missing files:")
        for err in report["errors"]:
            print(f"  - [{err['error_type']}] {err['source']}: {err['message']}")

    print(
        "\nStatus              : "
        + ("COMPLETE" if report["complete"] else "INCOMPLETE (see errors above)")
    )


def main() -> int:
    _configure_logging()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    records, errors = load_all_pdfs(DATA_DIR)
    save_extracted_pages(records, EXTRACTED_JSONL_PATH)
    report = generate_extraction_report(
        records=records,
        errors=errors,
        output_path=REPORT_JSON_PATH,
        expected_pdf_count=len(EXPECTED_PDF_CATEGORIES),
    )

    _print_summary(report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
