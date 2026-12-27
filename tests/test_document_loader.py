"""Unit tests for Stage 2 PDF loading, extraction, JSONL output, and reporting."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.document_loader import (  # noqa: E402
    extract_text_from_pdf,
    generate_extraction_report,
    load_all_pdfs,
    save_extracted_pages,
)


def _create_pdf(path: Path, pages: list[str], password: str | None = None) -> Path:
    """Create a small temporary PDF for unit tests (never project knowledge-base data)."""
    doc = pymupdf.open()
    for content in pages:
        page = doc.new_page()
        if content:
            page.insert_text((72, 72), content)
    save_kwargs = {}
    if password:
        save_kwargs = {
            "encryption": pymupdf.PDF_ENCRYPT_AES_256,
            "user_pw": password,
            "owner_pw": password,
        }
    doc.save(str(path), **save_kwargs)
    doc.close()
    return path


def test_extract_text_page_numbering_and_metadata(tmp_path: Path) -> None:
    pdf_path = _create_pdf(
        tmp_path / "sample_1.pdf",
        ["Test page one content for extraction check.", "Test page two content."],
    )

    records = extract_text_from_pdf(pdf_path, category="fixed_deposits_wealth")

    assert len(records) == 2
    assert records[0]["metadata"]["source"] == "sample_1.pdf"
    assert records[0]["metadata"]["page"] == 1
    assert records[0]["metadata"]["category"] == "fixed_deposits_wealth"
    assert "page one" in records[0]["text"]
    assert records[1]["metadata"]["page"] == 2
    assert "page two" in records[1]["text"]


def test_preserves_unicode_and_rupee_symbol(tmp_path: Path) -> None:
    # Use a built-in Unicode-capable font or embed text via insert_text fallback check.
    # PyMuPDF's default Helvetica lacks the ₹ glyph, so verify UTF-8 JSONL preservation
    # using a record containing ₹ and accented Unicode text as well as PDF Unicode text.
    unicode_record = {
        "text": "Minimum amount: ₹1,000 at 7.25% — café",
        "metadata": {
            "source": "sample_1.pdf",
            "page": 1,
            "category": "fixed_deposits_wealth",
            "char_count": 38,
        },
    }
    jsonl_path = tmp_path / "extracted_pages.jsonl"
    save_extracted_pages([unicode_record], jsonl_path)

    raw = jsonl_path.read_text(encoding="utf-8")
    assert "₹1,000" in raw
    assert "café" in raw

    lines = raw.strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed == unicode_record


def test_empty_page_is_preserved_and_flagged(tmp_path: Path) -> None:
    pdf_path = _create_pdf(
        tmp_path / "sample_2.pdf",
        [
            "This test page has enough text to exceed the short page threshold comfortably.",
            "",
        ],
    )

    records = extract_text_from_pdf(pdf_path, category="payments_upi_refunds")
    assert len(records) == 2
    assert records[1]["metadata"]["page"] == 2
    assert records[1]["text"].strip() == ""

    report_path = tmp_path / "report.json"
    report = generate_extraction_report(
        records=records,
        errors=[],
        output_path=report_path,
        expected_pdf_count=1,
    )

    assert report["total_pages"] == 2
    assert report["pages_with_text"] == 1
    assert report["empty_page_count"] == 1
    assert report["empty_pages"][0]["page"] == 2
    assert report_path.exists()


def test_missing_pdf_is_reported(tmp_path: Path) -> None:
    _create_pdf(tmp_path / "sample_1.pdf", ["Only one file is present for this test."])

    records, errors = load_all_pdfs(
        tmp_path,
        expected_pdfs={
            "sample_1.pdf": "fixed_deposits_wealth",
            "sample_2.pdf": "payments_upi_refunds",
        },
    )

    assert len(records) == 1
    assert len(errors) == 1
    assert errors[0]["source"] == "sample_2.pdf"
    assert errors[0]["error_type"] == "missing_file"

    report = generate_extraction_report(
        records=records,
        errors=errors,
        output_path=tmp_path / "report.json",
        expected_pdf_count=2,
    )
    assert report["complete"] is False
    assert report["processed_pdf_count"] == 1
    assert report["missing_files"] == ["sample_2.pdf"]


def test_invalid_pdf_does_not_stop_valid_pdfs(tmp_path: Path) -> None:
    _create_pdf(tmp_path / "sample_1.pdf", ["Valid test PDF content for page one."])
    invalid_path = tmp_path / "sample_2.pdf"
    invalid_path.write_bytes(b"not a real pdf document")

    records, errors = load_all_pdfs(
        tmp_path,
        expected_pdfs={
            "sample_1.pdf": "fixed_deposits_wealth",
            "sample_2.pdf": "payments_upi_refunds",
        },
    )

    assert len(records) == 1
    assert records[0]["metadata"]["source"] == "sample_1.pdf"
    assert len(errors) == 1
    assert errors[0]["source"] == "sample_2.pdf"
    assert errors[0]["error_type"] == "invalid_pdf"


def test_password_protected_pdf_raises_value_error(tmp_path: Path) -> None:
    locked_pdf = _create_pdf(
        tmp_path / "locked.pdf",
        ["Secret test page"],
        password="test-password",
    )

    with pytest.raises(ValueError, match="password-protected"):
        extract_text_from_pdf(locked_pdf, category="kyc_compliance_security")


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        extract_text_from_pdf(tmp_path / "does_not_exist.pdf")
