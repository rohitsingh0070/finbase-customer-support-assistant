"""Unit tests for Stage 4 document chunking and metadata management."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services.chunking import (  # noqa: E402
    ChunkingConfig,
    chunk_document_pages,
    create_chunk_metadata,
    detect_section_heading,
    generate_chunk_id,
    generate_chunking_report,
    save_chunks,
    split_text_into_chunks,
)


def test_short_text_produces_single_chunk() -> None:
    cfg = ChunkingConfig(chunk_size=700, chunk_overlap=100)
    chunks = split_text_into_chunks("Short synthetic paragraph for testing.", cfg)
    assert len(chunks) == 1
    assert chunks[0] == "Short synthetic paragraph for testing."


def test_long_text_produces_multiple_chunks_with_overlap() -> None:
    paragraphs = [
        f"Paragraph {i}: This synthetic sentence verifies chunk splitting and overlap behavior accurately."
        for i in range(1, 15)
    ]
    text = "\n\n".join(paragraphs)
    cfg = ChunkingConfig(chunk_size=260, chunk_overlap=60, min_chunk_size=40, max_chunk_size=400)

    chunks = split_text_into_chunks(text, cfg)

    assert len(chunks) > 2
    # Consecutive chunks should share tail text when overlap fits within max_chunk_size.
    assert any(
        chunks[i].startswith(chunks[i - 1][-40:].split()[-1]) or chunks[i - 1].split()[-1] in chunks[i][:100]
        for i in range(1, len(chunks))
    )


def test_paragraph_boundaries_and_headings_preserved() -> None:
    text = (
        "Section 1: Account Overview\n\n"
        "This first synthetic paragraph explains general eligibility rules clearly.\n\n"
        "Section 2: Fee Schedule\n\n"
        "This second synthetic paragraph notes a 3.49% rate and 18% GST applicability."
    )
    cfg = ChunkingConfig(chunk_size=140, chunk_overlap=20, min_chunk_size=20, max_chunk_size=260)
    chunks = split_text_into_chunks(text, cfg)

    assert any("Section 1: Account Overview" in c for c in chunks)
    assert any("Section 2: Fee Schedule" in c for c in chunks)
    assert detect_section_heading(chunks[0]) == "Section 1: Account Overview"


def test_lists_and_faq_stay_together() -> None:
    text = (
        "1. First numbered clause explaining rules.\n"
        "2. Second numbered clause explaining limits.\n"
        "• Bullet point one\n"
        "• Bullet point two\n\n"
        "Q: What is the settlement timeline?\n\n"
        "A: Settlement occurs within T+2 business days."
    )
    cfg = ChunkingConfig(chunk_size=400, chunk_overlap=50, min_chunk_size=20, max_chunk_size=500)
    chunks = split_text_into_chunks(text, cfg)

    assert any(
        "Q: What is the settlement timeline?" in c and "T+2 business days" in c
        for c in chunks
    )
    assert any("1. First numbered clause" in c and "• Bullet point one" in c for c in chunks)


def test_financial_values_preserved_verbatim() -> None:
    text = (
        "Policy TEST-CODE-2026: Minimum deposit is ₹1,00,000 at 3.49% with 18% GST "
        "and T+2 business days settlement effective October 1, 2026."
    )
    cfg = ChunkingConfig(chunk_size=700, chunk_overlap=100)
    chunks = split_text_into_chunks(text, cfg)
    joined = " ".join(chunks)

    for token in ("₹1,00,000", "3.49%", "18% GST", "T+2 business days", "TEST-CODE-2026", "October 1, 2026"):
        assert token in joined


def test_metadata_and_multipage_provenance() -> None:
    record = {
        "text": "Multi-page synthetic text.",
        "metadata": {
            "source": "sample_1.pdf",
            "category": "fixed_deposits_wealth",
            "page": 2,
            "pages": [2, 3],
        },
    }
    meta = create_chunk_metadata(record, chunk_index=4, section="Section 2: Terms")

    assert meta["source"] == "sample_1.pdf"
    assert meta["category"] == "fixed_deposits_wealth"
    assert meta["page"] == 2
    assert meta["page_start"] == 2
    assert meta["page_end"] == 3
    assert meta["pages"] == [2, 3]
    assert meta["chunk_index"] == 4
    assert meta["section"] == "Section 2: Terms"


def test_chunk_ids_are_unique_and_deterministic() -> None:
    id1 = generate_chunk_id("sample_1.pdf", [1], 0, "Alpha text")
    id2 = generate_chunk_id("sample_1.pdf", [1], 0, "Alpha text")
    id3 = generate_chunk_id("sample_1.pdf", [1], 1, "Alpha text")

    assert id1 == id2
    assert id1 != id3


def test_empty_page_and_invalid_record_handling() -> None:
    records = [
        {
            "text": "Section 1: Valid\n\nValid content for chunking verification with sufficient length.",
            "metadata": {"source": "sample_1.pdf", "page": 1, "category": "cat_a"},
        },
        {
            "text": "   ",
            "metadata": {"source": "sample_1.pdf", "page": 2, "category": "cat_a"},
        },
        {"text": None, "metadata": {"source": "bad.pdf", "page": 1, "category": "bad"}},
    ]

    chunks, stats = chunk_document_pages(records)

    assert len(chunks) == 1
    assert stats["empty_page_count"] == 1
    assert len(stats["errors"]) == 1
    assert stats["errors"][0]["error_type"] == "invalid_record"


def test_save_chunks_jsonl_and_report_statistics(tmp_path: Path) -> None:
    records = [
        {
            "text": "Section 1: Deposits\n\nMinimum amount is ₹1,00,000 at 3.49% interest rate for eligible customers.",
            "metadata": {"source": "sample_1.pdf", "page": 1, "category": "fixed_deposits_wealth"},
        },
        {
            "text": "Section 2: Refunds\n\nRefunds settle within T+2 business days subject to verification checks.",
            "metadata": {"source": "sample_2.pdf", "page": 1, "category": "payments_upi_refunds"},
        },
    ]

    chunks, stats = chunk_document_pages(records)
    chunks_path = tmp_path / "chunks.jsonl"
    report_path = tmp_path / "chunking_report.json"

    save_chunks(chunks, chunks_path)
    report = generate_chunking_report(chunks, report_path, stats)

    raw = chunks_path.read_text(encoding="utf-8")
    assert "₹1,00,000" in raw
    loaded = [json.loads(line) for line in raw.strip().splitlines()]
    assert len(loaded) == len(chunks)

    assert report_path.exists()
    assert report["total_input_pages"] == 2
    assert report["total_chunks"] == 2
    assert report["source_documents_processed"] == 2
    assert report["chunks_per_document"] == {"sample_1.pdf": 1, "sample_2.pdf": 1}
    assert report["error_count"] == 0
