"""Unit tests for Stage 3 text cleaning and preprocessing service."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.preprocessing import (  # noqa: E402
    clean_whitespace,
    generate_preprocessing_report,
    load_extracted_pages,
    normalize_unicode,
    preprocess_all_pages,
    preprocess_page,
    preserve_document_structure,
    remove_extraction_artifacts,
    save_processed_pages,
)


def test_normalize_unicode_preserves_rupee_and_symbols() -> None:
    raw = "Amount:\u00a0₹1,00,000\u200b at 3.49%\r\nGST: 18% — café\r\n"
    result = normalize_unicode(raw)

    assert "₹1,00,000" in result
    assert "3.49%" in result
    assert "18%" in result
    assert "café" in result
    assert "\u00a0" not in result
    assert "\u200b" not in result
    assert "\r" not in result


def test_clean_whitespace_preserves_paragraphs() -> None:
    raw = "  First   paragraph   line.  \n\n\n\nSecond\t\tparagraph line.   "
    cleaned = clean_whitespace(raw)

    assert cleaned == "First paragraph line.\n\nSecond paragraph line."


def test_remove_extraction_artifacts_keeps_policy_content() -> None:
    raw = (
        "Section 1: Overview\f\n"
        "-------------------\n"
        "==========\n"
        "Policy Code: TEST-POL-001\n"
        "• Condition one\n"
        "1. First clause with ₹50,000 limit\n"
    )
    cleaned = remove_extraction_artifacts(raw)

    assert "\f" not in cleaned
    assert "-------------------" not in cleaned
    assert "==========" not in cleaned
    assert "Section 1: Overview" in cleaned
    assert "Policy Code: TEST-POL-001" in cleaned
    assert "• Condition one" in cleaned
    assert "1. First clause with ₹50,000 limit" in cleaned


def test_preserve_document_structure_keeps_headings_and_faqs() -> None:
    raw = (
        "Section 2: Settlement\n"
        "1. T+2 business days timeline\n"
        "•\tBullet item text\n"
        "Q: How is tax applied?\n"
        "A: 18% GST applies where stated."
    )
    structured = preserve_document_structure(raw)

    assert "Section 2: Settlement" in structured
    assert "1. T+2 business days timeline" in structured
    assert "• Bullet item text" in structured
    assert "Q: How is tax applied?" in structured
    assert "A: 18% GST applies where stated." in structured


def test_preprocess_page_preserves_metadata_and_original_text() -> None:
    record = {
        "text": "  Test  Heading\n\nAmount: ₹1,00,000 | Rate: 3.49% | T+2 business days  ",
        "metadata": {
            "source": "sample_1.pdf",
            "page": 3,
            "category": "fixed_deposits_wealth",
            "char_count": 69,
        },
    }

    result = preprocess_page(record)

    assert result["original_text"] == record["text"]
    assert "₹1,00,000" in result["text"]
    assert "3.49%" in result["text"]
    assert "T+2 business days" in result["text"]
    assert result["metadata"]["source"] == "sample_1.pdf"
    assert result["metadata"]["page"] == 3
    assert result["metadata"]["category"] == "fixed_deposits_wealth"
    assert result["metadata"]["preprocessing"]["is_empty"] is False


def test_empty_page_handling() -> None:
    record = {
        "text": "   \n\f\n  ",
        "metadata": {
            "source": "sample_2.pdf",
            "page": 5,
            "category": "payments_upi_refunds",
        },
    }

    result = preprocess_page(record)

    assert result["text"] == ""
    assert result["original_text"] == "   \n\f\n  "
    assert result["metadata"]["preprocessing"]["is_empty"] is True


def test_preprocess_all_pages_isolates_invalid_records() -> None:
    records = [
        {
            "text": "Valid synthetic page text.",
            "metadata": {"source": "sample_1.pdf", "page": 1, "category": "cat_a"},
        },
        {"text": 12345, "metadata": {"source": "bad.pdf", "page": 1, "category": "bad"}},
        {
            "text": "Another valid page.",
            "metadata": {"source": "sample_1.pdf", "page": 2, "category": "cat_a"},
        },
    ]

    processed, errors = preprocess_all_pages(records)

    assert len(processed) == 2
    assert len(errors) == 1
    assert errors[0]["record_index"] == 2
    assert processed[0]["metadata"]["page"] == 1
    assert processed[1]["metadata"]["page"] == 2


def test_save_load_jsonl_and_report(tmp_path: Path) -> None:
    raw = [
        {
            "text": "  Policy TEST-01\n\nLimit: ₹1,00,000 (18% GST)  ",
            "metadata": {"source": "sample_1.pdf", "page": 1, "category": "cat_a"},
        },
        {
            "text": "",
            "metadata": {"source": "sample_1.pdf", "page": 2, "category": "cat_a"},
        },
    ]
    processed, errors = preprocess_all_pages(raw)

    jsonl_path = tmp_path / "processed_pages.jsonl"
    save_processed_pages(processed, jsonl_path)

    raw_text = jsonl_path.read_text(encoding="utf-8")
    assert "₹1,00,000" in raw_text
    lines = raw_text.strip().splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["metadata"]["source"] == "sample_1.pdf"

    report_path = tmp_path / "preprocessing_report.json"
    report = generate_preprocessing_report(
        records=processed,
        errors=errors,
        output_path=report_path,
        input_record_count=len(raw),
    )

    assert report_path.exists()
    assert report["input_record_count"] == 2
    assert report["processed_record_count"] == 2
    assert report["empty_page_count"] == 1
    assert report["financial_mismatch_count"] == 0
    assert report["error_count"] == 0


def test_load_extracted_pages_handles_malformed_line(tmp_path: Path) -> None:
    bad_jsonl = tmp_path / "extracted_pages.jsonl"
    bad_jsonl.write_text(
        '{"text": "ok", "metadata": {"source": "s.pdf", "page": 1, "category": "c"}}\n'
        "{not valid json}\n",
        encoding="utf-8",
    )

    records, errors = load_extracted_pages(bad_jsonl)

    assert len(records) == 1
    assert len(errors) == 1
    assert errors[0]["error_type"] == "invalid_jsonl"
