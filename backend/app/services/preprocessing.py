"""Text cleaning and preprocessing service for FinBase RAG documents (Stage 3)."""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Invisible zero-width characters that can break matching without carrying meaning.
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")

# Non-printable ASCII control chars except newline (\n) and tab (\t).
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Standalone decorative divider lines (4+ repeated punctuation/rule symbols only).
_DECORATIVE_LINE_RE = re.compile(r"^[ \t]*([-=_*~•·─━═─–—]{4,})[ \t]*$")

# Excessive horizontal whitespace inside a line.
_HORIZONTAL_WS_RE = re.compile(r"[ \t]{2,}")

# Three or more consecutive blank lines -> collapse to one blank line (\n\n).
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")

# Patterns for verifying key financial tokens are never lost during cleaning.
_FINANCIAL_TOKEN_RE = re.compile(
    r"(?:₹\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%|\bT\+\d+\b|\b\d{1,3}(?:,\d{2,3})+\b)"
)

# Heuristic table check (warn only; never rewrite guessed table structure).
_MULTI_SPACE_COLUMN_RE = re.compile(r"\S {3,}\S")
_CURRENCY_OR_PERCENT_RE = re.compile(r"[₹%]")

REQUIRED_METADATA_FIELDS = ("source", "page", "category")

TRANSFORMATION_SUMMARY = [
    "unicode_nfc_normalization (preserves ₹, currency, and math symbols)",
    "non_breaking_space_and_line_ending_normalization",
    "zero_width_and_control_character_removal",
    "standalone_decorative_divider_line_removal",
    "horizontal_and_excess_blank_line_whitespace_cleaning",
    "document_structure_preservation (headings, bullets, numbered clauses, FAQs)",
    "financial_token_preservation_verification (warn on drift)",
]


def normalize_unicode(text: str) -> str:
    """Normalize Unicode using non-destructive NFC while preserving ₹ and symbols."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.replace("\u00a0", " ").replace("\u202f", " ")
    normalized = _ZERO_WIDTH_RE.sub("", normalized)
    return normalized


def remove_extraction_artifacts(text: str) -> str:
    """Remove clearly meaningless control chars and standalone decorative dividers."""
    cleaned = _CONTROL_CHARS_RE.sub("", text)
    kept_lines: list[str] = []
    for line in cleaned.split("\n"):
        if _DECORATIVE_LINE_RE.match(line):
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines)


def clean_whitespace(text: str) -> str:
    """Normalize redundant spaces and blank lines while preserving paragraph breaks."""
    cleaned_lines = [
        _HORIZONTAL_WS_RE.sub(" ", line).strip(" \t")
        for line in text.split("\n")
    ]
    joined = "\n".join(cleaned_lines)
    joined = _EXCESS_NEWLINES_RE.sub("\n\n", joined)
    return joined.strip()


def preserve_document_structure(text: str) -> str:
    """Keep headings, lists, numbered clauses, FAQs, and table values intact.

    This step performs only minimal, non-destructive spacing normalization so
    downstream chunkers and readers see clear line boundaries without rewriting
    any financial policy wording or guessing table layouts.
    """
    if not text:
        return ""

    normalized_lines: list[str] = []
    for line in text.split("\n"):
        # Ensure bullet markers followed by glued text? Leave untouched if no clear gap;
        # normalize tab-separated single bullet leader to a single space.
        if line.startswith("•\t"):
            line = "• " + line[2:].lstrip()
        normalized_lines.append(line)

    result = "\n".join(normalized_lines)
    return _EXCESS_NEWLINES_RE.sub("\n\n", result).strip()


def _detect_suspicious_warnings(
    original_text: str,
    cleaned_text: str,
) -> list[str]:
    """Check for replacement chars, potential flattened tables, or token drift."""
    warnings: list[str] = []

    if "\ufffd" in cleaned_text:
        warnings.append(
            "Contains Unicode replacement character (); inspect source PDF encoding."
        )

    orig_tokens = _FINANCIAL_TOKEN_RE.findall(original_text)
    cleaned_tokens = _FINANCIAL_TOKEN_RE.findall(cleaned_text)
    if sorted(orig_tokens) != sorted(cleaned_tokens):
        warnings.append(
            "Financial token mismatch detected between original and cleaned text."
        )

    lines = [line for line in cleaned_text.splitlines() if line.strip()]
    if lines:
        tab_or_pipe_lines = sum(1 for line in lines if "\t" in line or "|" in line)
        spaced_col_lines = sum(
            1 for line in lines if _MULTI_SPACE_COLUMN_RE.search(line)
        )
        short_num_lines = sum(
            1
            for line in lines
            if len(line.strip()) <= 28
            and (
                any(ch.isdigit() for ch in line)
                or _CURRENCY_OR_PERCENT_RE.search(line)
            )
        )
        if (
            tab_or_pipe_lines >= 2
            or spaced_col_lines >= 2
            or (short_num_lines >= 8 and short_num_lines / len(lines) >= 0.3)
        ):
            warnings.append(
                "Possible table formatting detected; verify row/column alignment manually."
            )

    return warnings


def _validate_record(record: Any) -> tuple[str, dict[str, Any]]:
    """Validate that a Stage 2 record has required text and metadata fields."""
    if not isinstance(record, dict):
        raise ValueError("Record must be a JSON object.")

    if "text" not in record or not isinstance(record["text"], str):
        raise ValueError("Record is missing a valid string 'text' field.")

    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Record is missing a valid dict 'metadata' field.")

    missing = [key for key in REQUIRED_METADATA_FIELDS if key not in metadata]
    if missing:
        raise ValueError(f"Record metadata missing required field(s): {missing}")

    return record["text"], metadata


def preprocess_page(record: dict[str, Any]) -> dict[str, Any]:
    """Clean a single extracted page record while preserving original text and metadata."""
    original_text, metadata = _validate_record(record)

    transformations_applied: list[str] = []

    step_unicode = normalize_unicode(original_text)
    if step_unicode != original_text:
        transformations_applied.append("unicode_normalization")

    step_artifacts = remove_extraction_artifacts(step_unicode)
    if step_artifacts != step_unicode:
        transformations_applied.append("artifact_removal")

    step_whitespace = clean_whitespace(step_artifacts)
    if step_whitespace != step_artifacts:
        transformations_applied.append("whitespace_cleaning")

    cleaned_text = preserve_document_structure(step_whitespace)
    if cleaned_text != step_whitespace:
        transformations_applied.append("structure_preservation")

    warnings = _detect_suspicious_warnings(original_text, cleaned_text)
    is_empty = len(cleaned_text.strip()) == 0

    updated_metadata = dict(metadata)
    updated_metadata["char_count"] = len(cleaned_text)
    updated_metadata["original_char_count"] = len(original_text)
    updated_metadata["preprocessing"] = {
        "is_empty": is_empty,
        "transformations": transformations_applied,
        "warnings": warnings,
    }

    return {
        "text": cleaned_text,
        "original_text": original_text,
        "metadata": updated_metadata,
    }


def preprocess_all_pages(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Preprocess all page records while preserving order and isolating bad records."""
    processed_records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for index, record in enumerate(records, start=1):
        try:
            processed_records.append(preprocess_page(record))
        except Exception as exc:
            meta = record.get("metadata", {}) if isinstance(record, dict) else {}
            message = f"Failed to preprocess record #{index}: {exc}"
            logger.error(message)
            errors.append(
                {
                    "record_index": index,
                    "source": meta.get("source"),
                    "page": meta.get("page"),
                    "error_type": "preprocessing_error",
                    "message": message,
                }
            )

    logger.info(
        "Preprocessed %d record(s) with %d error(s)",
        len(processed_records),
        len(errors),
    )
    return processed_records, errors


def load_extracted_pages(
    input_path: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load and parse UTF-8 JSONL records produced in Stage 2.

    Malformed JSONL lines are recorded in ``errors`` instead of crashing the run.
    """
    in_file = Path(input_path)
    if not in_file.exists() or not in_file.is_file():
        raise FileNotFoundError(f"Input JSONL file not found: {in_file}")

    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    try:
        content = in_file.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Unicode decoding error reading '{in_file}': {exc}") from exc

    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            parsed = json.loads(stripped)
            records.append(parsed)
        except json.JSONDecodeError as exc:
            message = f"Invalid JSON on line {line_number}: {exc}"
            logger.error(message)
            errors.append(
                {
                    "line_number": line_number,
                    "source": in_file.name,
                    "page": None,
                    "error_type": "invalid_jsonl",
                    "message": message,
                }
            )

    logger.info(
        "Loaded %d valid JSONL record(s) from %s (%d parse error(s))",
        len(records),
        in_file,
        len(errors),
    )
    return records, errors


def save_processed_pages(
    records: list[dict[str, Any]],
    output_path: Path | str,
) -> Path:
    """Write processed page records as UTF-8 JSONL (one JSON object per line)."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    with out_file.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    logger.info("Saved %d processed record(s) to %s", len(records), out_file)
    return out_file


def generate_preprocessing_report(
    records: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    output_path: Path | str,
    input_record_count: int,
) -> dict[str, Any]:
    """Generate and save preprocessing_report.json with quality and error stats."""
    per_doc: dict[str, dict[str, Any]] = {}
    warning_entries: list[dict[str, Any]] = []
    empty_pages: list[dict[str, Any]] = []
    financial_mismatch_count = 0
    records_with_warnings_count = 0

    for record in records:
        meta = record.get("metadata", {})
        prep_meta = meta.get("preprocessing", {})
        source = meta.get("source", "unknown")
        page = meta.get("page")
        category = meta.get("category", "uncategorized")
        warnings: list[str] = prep_meta.get("warnings", [])
        is_empty: bool = prep_meta.get("is_empty", False)

        doc_stat = per_doc.setdefault(
            source,
            {
                "category": category,
                "page_count": 0,
                "empty_page_count": 0,
                "warning_page_count": 0,
                "original_total_chars": 0,
                "cleaned_total_chars": 0,
            },
        )
        doc_stat["page_count"] += 1
        doc_stat["original_total_chars"] += meta.get("original_char_count", 0)
        doc_stat["cleaned_total_chars"] += meta.get("char_count", 0)

        if is_empty:
            doc_stat["empty_page_count"] += 1
            empty_pages.append({"source": source, "page": page})

        if warnings:
            records_with_warnings_count += 1
            doc_stat["warning_page_count"] += 1
            for warning in warnings:
                if "Financial token mismatch" in warning:
                    financial_mismatch_count += 1
                warning_entries.append(
                    {"source": source, "page": page, "warning": warning}
                )

    report: dict[str, Any] = {
        "input_record_count": input_record_count,
        "processed_record_count": len(records),
        "empty_page_count": len(empty_pages),
        "suspicious_page_count": records_with_warnings_count,
        "records_with_warnings_count": records_with_warnings_count,
        "financial_mismatch_count": financial_mismatch_count,
        "error_count": len(errors),
        "transformations_performed": TRANSFORMATION_SUMMARY,
        "per_document_stats": per_doc,
        "empty_pages": empty_pages,
        "warnings": warning_entries,
        "errors": errors,
        "note": (
            "Preprocessing completion confirms structural processing only; "
            "flagged table pages should still be visually verified against source PDFs."
        ),
    }

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)

    logger.info("Saved preprocessing report to %s", out_file)
    return report
