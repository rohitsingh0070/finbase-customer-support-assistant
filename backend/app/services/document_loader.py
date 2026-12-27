"""PDF loading, text extraction, JSONL persistence, and reporting service (Stage 2)."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

import pymupdf  # PyMuPDF

logger = logging.getLogger(__name__)

# Mapping of the six expected knowledge-base PDF filenames to category slugs.
EXPECTED_PDF_CATEGORIES: dict[str, str] = {
    "sample_1.pdf": "fixed_deposits_wealth",
    "sample_2.pdf": "payments_upi_refunds",
    "sample_3.pdf": "credit_cards",
    "sample_4.pdf": "savings_banking_operations",
    "sample_5.pdf": "personal_loans",
    "sample_6.pdf": "kyc_compliance_security",
}

SHORT_PAGE_CHAR_THRESHOLD = 50
_MULTI_SPACE_COLUMN_RE = re.compile(r"\S {3,}\S")
_CURRENCY_OR_PERCENT_RE = re.compile(r"[₹%]")


def _detect_table_warning(text: str) -> str | None:
    """Heuristically flag pages whose extracted text may contain table alignment issues."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None

    tab_or_pipe_lines = sum(1 for line in lines if "\t" in line or "|" in line)
    spaced_column_lines = sum(1 for line in lines if _MULTI_SPACE_COLUMN_RE.search(line))
    short_numeric_lines = sum(
        1
        for line in lines
        if len(line.strip()) <= 28
        and (any(ch.isdigit() for ch in line) or _CURRENCY_OR_PERCENT_RE.search(line))
    )

    reasons: list[str] = []
    if tab_or_pipe_lines >= 2:
        reasons.append(f"{tab_or_pipe_lines} lines with tab/pipe delimiters")
    if spaced_column_lines >= 2:
        reasons.append(f"{spaced_column_lines} lines with wide inter-column spacing")
    if short_numeric_lines >= 8 and short_numeric_lines / len(lines) >= 0.3:
        reasons.append(
            f"{short_numeric_lines}/{len(lines)} short numeric/currency lines "
            "(possible flattened table)"
        )

    if not reasons:
        return None

    return (
        "Possible table layout detected ("
        + "; ".join(reasons)
        + "). Verify column/row alignment manually against the original PDF."
    )


def extract_text_from_pdf(
    pdf_path: Path | str,
    category: str = "uncategorized",
) -> list[dict[str, Any]]:
    """Extract raw text page-by-page from a single PDF using PyMuPDF.

    Preserves one-based page numbers and includes empty pages so missing
    content is never silently dropped.

    Raises:
        FileNotFoundError: If ``pdf_path`` does not exist.
        ValueError: If the file is not a valid PDF, is corrupted, or is password-protected.
    """
    path = Path(pdf_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")

    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise ValueError(f"Unable to open PDF '{path.name}': {exc}") from exc

    try:
        if doc.needs_pass:
            raise ValueError(
                f"PDF '{path.name}' is password-protected and cannot be extracted."
            )

        records: list[dict[str, Any]] = []
        for page_number, page in enumerate(doc, start=1):
            try:
                page_text = page.get_text("text")
            except Exception as exc:
                raise ValueError(
                    f"Failed to extract text from '{path.name}' page {page_number}: {exc}"
                ) from exc

            records.append(
                {
                    "text": page_text,
                    "metadata": {
                        "source": path.name,
                        "page": page_number,
                        "category": category,
                        "char_count": len(page_text),
                    },
                }
            )

        logger.info(
            "Extracted %d page(s) from %s (category=%s)",
            len(records),
            path.name,
            category,
        )
        return records
    finally:
        doc.close()


def load_all_pdfs(
    data_directory: Path | str,
    expected_pdfs: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load and extract all expected PDFs found in ``data_directory``.

    A missing or invalid PDF is recorded in ``errors`` and does not stop
    processing of the remaining valid PDFs.

    Returns:
        A tuple of ``(records, errors)``.
    """
    data_dir = Path(data_directory)
    pdf_map = expected_pdfs if expected_pdfs is not None else EXPECTED_PDF_CATEGORIES

    all_records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    if not data_dir.exists() or not data_dir.is_dir():
        message = f"Data directory does not exist: {data_dir}"
        logger.error(message)
        errors.append(
            {
                "source": str(data_dir),
                "category": None,
                "error_type": "missing_directory",
                "message": message,
            }
        )
        return all_records, errors

    for filename, category in pdf_map.items():
        pdf_path = data_dir / filename
        if not pdf_path.exists() or not pdf_path.is_file():
            message = f"Expected PDF is missing: {filename}"
            logger.warning(message)
            errors.append(
                {
                    "source": filename,
                    "category": category,
                    "error_type": "missing_file",
                    "message": message,
                }
            )
            continue

        try:
            doc_records = extract_text_from_pdf(pdf_path, category=category)
            all_records.extend(doc_records)
        except ValueError as exc:
            message = str(exc)
            error_type = (
                "password_protected"
                if "password-protected" in message.lower()
                else "invalid_pdf"
            )
            logger.error("Extraction error for %s: %s", filename, message)
            errors.append(
                {
                    "source": filename,
                    "category": category,
                    "error_type": error_type,
                    "message": message,
                }
            )
        except Exception as exc:
            message = f"Unexpected error processing '{filename}': {exc}"
            logger.exception(message)
            errors.append(
                {
                    "source": filename,
                    "category": category,
                    "error_type": "extraction_error",
                    "message": message,
                }
            )

    return all_records, errors


def save_extracted_pages(
    records: list[dict[str, Any]],
    output_path: Path | str,
) -> Path:
    """Save extracted page records as UTF-8 JSONL (one JSON object per line)."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    with out_file.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            line = json.dumps(record, ensure_ascii=False)
            handle.write(f"{line}\n")

    logger.info("Saved %d extracted page record(s) to %s", len(records), out_file)
    return out_file


def generate_extraction_report(
    records: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    output_path: Path | str,
    expected_pdf_count: int = len(EXPECTED_PDF_CATEGORIES),
) -> dict[str, Any]:
    """Generate and save a JSON extraction report summarizing quality and issues."""
    per_doc: dict[str, dict[str, Any]] = {}
    empty_pages: list[dict[str, Any]] = []
    short_pages: list[dict[str, Any]] = []
    table_warnings: list[dict[str, Any]] = []
    pages_with_text = 0

    for record in records:
        text: str = record.get("text", "")
        meta: dict[str, Any] = record.get("metadata", {})
        source = meta.get("source", "unknown")
        page = meta.get("page")
        category = meta.get("category", "uncategorized")
        stripped_len = len(text.strip())
        char_count = len(text)

        doc_stat = per_doc.setdefault(
            source,
            {
                "category": category,
                "page_count": 0,
                "pages_with_text": 0,
                "empty_page_count": 0,
                "short_page_count": 0,
                "total_chars": 0,
            },
        )
        doc_stat["page_count"] += 1
        doc_stat["total_chars"] += char_count

        if stripped_len == 0:
            doc_stat["empty_page_count"] += 1
            empty_pages.append(
                {
                    "source": source,
                    "page": page,
                    "char_count": char_count,
                    "reason": "No extractable text found; flag for scanned-image/OCR review.",
                }
            )
        else:
            pages_with_text += 1
            doc_stat["pages_with_text"] += 1
            if stripped_len < SHORT_PAGE_CHAR_THRESHOLD:
                doc_stat["short_page_count"] += 1
                short_pages.append(
                    {
                        "source": source,
                        "page": page,
                        "char_count": stripped_len,
                        "reason": (
                            f"Page has fewer than {SHORT_PAGE_CHAR_THRESHOLD} "
                            "non-whitespace characters; review for scanned image or sparse content."
                        ),
                    }
                )

        table_warning = _detect_table_warning(text)
        if table_warning:
            table_warnings.append(
                {
                    "source": source,
                    "page": page,
                    "warning": table_warning,
                }
            )

    missing_files = [
        err["source"] for err in errors if err.get("error_type") == "missing_file"
    ]
    failed_files = [
        err for err in errors if err.get("error_type") != "missing_file"
    ]
    processed_pdf_count = len(per_doc)

    report: dict[str, Any] = {
        "expected_pdf_count": expected_pdf_count,
        "processed_pdf_count": processed_pdf_count,
        "complete": processed_pdf_count == expected_pdf_count and len(errors) == 0,
        "total_pages": len(records),
        "pages_with_text": pages_with_text,
        "empty_page_count": len(empty_pages),
        "short_page_count": len(short_pages),
        "table_warning_count": len(table_warnings),
        "missing_files": missing_files,
        "failed_files": failed_files,
        "errors": errors,
        "empty_pages": empty_pages,
        "short_pages": short_pages,
        "table_warnings": table_warnings,
        "per_document_stats": per_doc,
    }

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)

    logger.info("Saved extraction report to %s", out_file)
    return report
