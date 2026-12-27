"""Structure-aware document chunking and metadata management service (Stage 4)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

DEFAULT_CHUNK_SIZE = 700
DEFAULT_CHUNK_OVERLAP = 100
DEFAULT_MIN_CHUNK_SIZE = 120
DEFAULT_MAX_CHUNK_SIZE = 900

REQUIRED_METADATA_FIELDS = ("source", "page", "category")

# Patterns for reliable heading detection (conservative to avoid false positives).
_SECTION_PREFIX_RE = re.compile(
    r"^(?:Section|SECTION|Chapter|CHAPTER|Part|PART|Appendix|APPENDIX)\s+[\dA-Z]+(?:\.\d+)*[:.\-–]?\s+.+$"
)
_NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+){0,3}\.?\s+[A-Z][^\n]{2,90}$")
_FAQ_QUESTION_RE = re.compile(r"^(?:Q\s*\d*[:.)]|Question\s*\d*[:.)])\s*", re.IGNORECASE)
_FAQ_ANSWER_RE = re.compile(r"^(?:A\s*\d*[:.)]|Answer\s*\d*[:.)])\s*", re.IGNORECASE)

# Safe sentence boundary: whitespace following sentence punctuation that is NOT
# part of a decimal number (like 3.49%) or a short numbered list prefix (like "1. ").
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[!?])\s+|(?<=[A-Za-z₹%)\]])\.\s+")

# Financial tokens verified across input vs chunked output.
_FINANCIAL_TOKEN_RE = re.compile(
    r"(?:₹\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%|\bT\+\d+\b|\b\d{1,3}(?:,\d{2,3})+\b)"
)


class ChunkingConfig(BaseModel):
    """Configurable parameters controlling chunk size, overlap, and thresholds."""

    chunk_size: int = Field(default=DEFAULT_CHUNK_SIZE, gt=50)
    chunk_overlap: int = Field(default=DEFAULT_CHUNK_OVERLAP, ge=0)
    min_chunk_size: int = Field(default=DEFAULT_MIN_CHUNK_SIZE, ge=0)
    max_chunk_size: int = Field(default=DEFAULT_MAX_CHUNK_SIZE, gt=50)

    def model_post_init(self, __context: Any) -> None:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size.")
        if self.max_chunk_size < self.chunk_size:
            raise ValueError("max_chunk_size must be greater than or equal to chunk_size.")


def detect_section_heading(text: str) -> str | None:
    """Return the most reliable heading found in ``text``, or ``None``."""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or len(line) > 100:
            continue
        if _FAQ_QUESTION_RE.match(line) or _FAQ_ANSWER_RE.match(line):
            continue
        if _SECTION_PREFIX_RE.match(line):
            return line
        if _NUMBERED_HEADING_RE.match(line) and not line.endswith("."):
            return line
        # Conservative short heading check: no trailing period, mostly title/upper case,
        # no currency/percent noise, not a bullet item.
        if (
            4 <= len(line) <= 75
            and not line.startswith(("•", "-", "*", "▪"))
            and not line.endswith((".", ",", ";", ":", "?"))
            and any(ch.isalpha() for ch in line)
            and "₹" not in line
            and "%" not in line
            and (line.isupper() or (len(line.split()) <= 9 and line[0].isupper() and sum(w[0].isupper() for w in line.split() if w) / len(line.split()) >= 0.7))
        ):
            return line
    return None


def _looks_like_heading_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return False
    return detect_section_heading(stripped) == stripped


def _split_into_atomic_blocks(text: str) -> list[str]:
    """Group paragraphs, FAQ Q&A pairs, and heading prefixes into cohesive blocks."""
    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not raw_paragraphs:
        return []

    blocks: list[str] = []
    i = 0
    while i < len(raw_paragraphs):
        current = raw_paragraphs[i]

        # If a standalone FAQ question is immediately followed by its answer, keep them together.
        if (
            i + 1 < len(raw_paragraphs)
            and _FAQ_QUESTION_RE.match(current.splitlines()[0].strip())
            and _FAQ_ANSWER_RE.match(raw_paragraphs[i + 1].splitlines()[0].strip())
        ):
            blocks.append(f"{current}\n\n{raw_paragraphs[i + 1]}")
            i += 2
            continue

        # If a paragraph is purely a short heading, attach it to the next block.
        if (
            i + 1 < len(raw_paragraphs)
            and len(current.splitlines()) == 1
            and _looks_like_heading_line(current)
        ):
            blocks.append(f"{current}\n\n{raw_paragraphs[i + 1]}")
            i += 2
            continue

        blocks.append(current)
        i += 1

    return blocks


def _split_by_sentences_and_words(text: str, max_len: int) -> list[str]:
    """Recursively split oversized text: sentences -> lines -> words -> characters."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_len:
        return [cleaned]

    # Step 1: try line boundaries first (preserves lists and table rows cleanly).
    lines = [ln for ln in cleaned.split("\n") if ln.strip()]
    if len(lines) > 1:
        pieces: list[str] = []
        current = ""
        for line in lines:
            candidate = f"{current}\n{line}" if current else line
            if len(candidate) <= max_len:
                current = candidate
            else:
                if current:
                    pieces.append(current)
                if len(line) > max_len:
                    pieces.extend(_split_by_sentences_and_words(line, max_len))
                    current = ""
                else:
                    current = line
        if current:
            pieces.append(current)
        return pieces

    # Step 2: try sentence boundaries.
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]
    if len(sentences) > 1:
        # Restore periods removed by the lookbehind split where needed.
        rebuilt: list[str] = []
        cursor = 0
        for idx, seg in enumerate(sentences):
            pos = cleaned.find(seg, cursor)
            if idx < len(sentences) - 1 and pos != -1:
                end = pos + len(seg)
                if end < len(cleaned) and cleaned[end] == ".":
                    seg = seg + "."
                    end += 1
                cursor = end
            rebuilt.append(seg)

        pieces = []
        current = ""
        for sent in rebuilt:
            candidate = f"{current} {sent}" if current else sent
            if len(candidate) <= max_len:
                current = candidate
            else:
                if current:
                    pieces.append(current)
                if len(sent) > max_len:
                    pieces.extend(_split_by_words(sent, max_len))
                    current = ""
                else:
                    current = sent
        if current:
            pieces.append(current)
        return pieces

    # Step 3 & 4: words, then characters only as a last resort.
    return _split_by_words(cleaned, max_len)


def _split_by_words(text: str, max_len: int) -> list[str]:
    words = text.split(" ")
    if len(words) <= 1:
        return [text[i : i + max_len] for i in range(0, len(text), max_len)]

    pieces: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if len(candidate) <= max_len:
            current = candidate
        else:
            if current:
                pieces.append(current)
            if len(word) > max_len:
                pieces.extend([word[i : i + max_len] for i in range(0, len(word), max_len)])
                current = ""
            else:
                current = word
    if current:
        pieces.append(current)
    return pieces


def _extract_overlap_tail(text: str, overlap: int) -> str:
    """Take up to ``overlap`` trailing characters aligned to a word/line boundary."""
    if overlap <= 0 or not text:
        return ""
    if len(text) <= overlap:
        return text

    tail = text[-overlap:]
    # Prefer starting cleanly after a newline or space so words/values are not cut in half.
    nl_pos = tail.find("\n")
    if nl_pos != -1 and nl_pos < len(tail) - 1:
        return tail[nl_pos + 1 :].lstrip()

    sp_pos = tail.find(" ")
    if sp_pos != -1 and sp_pos < len(tail) - 1:
        return tail[sp_pos + 1 :].lstrip()

    return tail.lstrip()


def split_text_into_chunks(
    text: str,
    configuration: ChunkingConfig | None = None,
) -> list[str]:
    """Split ``text`` into coherent chunks honoring structure, size, and overlap."""
    cfg = configuration or ChunkingConfig()
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= cfg.chunk_size:
        return [cleaned]

    blocks = _split_into_atomic_blocks(cleaned)
    raw_chunks: list[str] = []
    current = ""

    for block in blocks:
        if len(block) > cfg.max_chunk_size:
            if current:
                raw_chunks.append(current)
                current = ""
            sub_chunks = _split_by_sentences_and_words(block, cfg.chunk_size)
            raw_chunks.extend(sub_chunks)
            continue

        candidate = f"{current}\n\n{block}" if current else block
        if len(candidate) <= cfg.chunk_size:
            current = candidate
        elif not current and len(block) <= cfg.max_chunk_size:
            # Preserve cohesive block (e.g., FAQ pair or heading+paragraph) up to max_chunk_size.
            raw_chunks.append(block)
        else:
            if current:
                raw_chunks.append(current)
            current = block

    if current:
        raw_chunks.append(current)

    if cfg.chunk_overlap <= 0 or len(raw_chunks) <= 1:
        return raw_chunks

    overlapped: list[str] = [raw_chunks[0]]
    for idx in range(1, len(raw_chunks)):
        tail = _extract_overlap_tail(raw_chunks[idx - 1], cfg.chunk_overlap)
        chunk_text = raw_chunks[idx]
        if tail and not chunk_text.startswith(tail):
            merged = f"{tail}\n\n{chunk_text}"
            if len(merged) <= cfg.max_chunk_size:
                overlapped.append(merged)
            else:
                overlapped.append(chunk_text)
        else:
            overlapped.append(chunk_text)

    return overlapped


def generate_chunk_id(
    source: str,
    page_information: int | list[int] | str,
    chunk_index: int,
    text: str,
) -> str:
    """Generate a deterministic, unique chunk identifier."""
    stem = Path(source).stem
    if isinstance(page_information, list):
        page_key = "-".join(str(p) for p in page_information)
    else:
        page_key = str(page_information)
    digest = hashlib.sha256(
        f"{source}|{page_key}|{chunk_index}|{text}".encode("utf-8")
    ).hexdigest()[:12]
    return f"{stem}_c{chunk_index:04d}_{digest}"


def create_chunk_metadata(
    record: dict[str, Any],
    chunk_index: int,
    section: str | None,
) -> dict[str, Any]:
    """Build consistent metadata preserving single- or multi-page provenance."""
    src_meta = record["metadata"]
    pages_field = src_meta.get("pages")
    if isinstance(pages_field, list) and pages_field:
        pages = [int(p) for p in pages_field]
        page_start = min(pages)
        page_end = max(pages)
        page_value = page_start
    else:
        page_value = int(src_meta["page"])
        pages = [page_value]
        page_start = page_value
        page_end = page_value

    return {
        "source": src_meta["source"],
        "category": src_meta["category"],
        "page": page_value,
        "page_start": page_start,
        "page_end": page_end,
        "pages": pages,
        "chunk_index": chunk_index,
        "section": section,
    }


def _validate_processed_record(record: Any) -> tuple[str, dict[str, Any]]:
    if not isinstance(record, dict):
        raise ValueError("Record must be a JSON object.")
    if "text" not in record or not isinstance(record["text"], str):
        raise ValueError("Record is missing a valid string 'text' field.")
    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        raise ValueError("Record is missing a valid dict 'metadata' field.")
    missing = [field for field in REQUIRED_METADATA_FIELDS if field not in metadata]
    if missing:
        raise ValueError(f"Record metadata missing required field(s): {missing}")
    return record["text"], metadata


def chunk_document_pages(
    records: list[dict[str, Any]],
    configuration: ChunkingConfig | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Chunk preprocessed page records in order while maintaining metadata provenance.

    Returns:
        A tuple ``(chunks, stats)`` where ``stats`` includes counts, warnings,
        empty pages, and any per-record errors.
    """
    cfg = configuration or ChunkingConfig()
    chunks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    empty_pages = 0
    doc_chunk_counts: dict[str, int] = {}
    doc_active_section: dict[str, str | None] = {}

    for idx, record in enumerate(records, start=1):
        try:
            text, metadata = _validate_processed_record(record)
        except ValueError as exc:
            meta = record.get("metadata", {}) if isinstance(record, dict) else {}
            msg = f"Invalid record #{idx}: {exc}"
            logger.error(msg)
            errors.append(
                {
                    "record_index": idx,
                    "source": meta.get("source"),
                    "page": meta.get("page"),
                    "error_type": "invalid_record",
                    "message": msg,
                }
            )
            continue

        source = metadata["source"]
        page = metadata["page"]

        if not text.strip():
            empty_pages += 1
            logger.info("Skipping empty page %s p%s (recorded in stats).", source, page)
            continue

        try:
            page_chunks = split_text_into_chunks(text, cfg)
        except Exception as exc:
            msg = f"Chunking failed for {source} p{page}: {exc}"
            logger.exception(msg)
            errors.append(
                {
                    "record_index": idx,
                    "source": source,
                    "page": page,
                    "error_type": "chunking_error",
                    "message": msg,
                }
            )
            continue

        # Carry forward last detected heading within each document if a chunk has none.
        active_section = doc_active_section.get(source)
        orig_tokens = sorted(_FINANCIAL_TOKEN_RE.findall(text))
        combined_chunk_text = "\n".join(page_chunks)
        chunk_tokens_set = set(_FINANCIAL_TOKEN_RE.findall(combined_chunk_text))
        missing_tokens = [tok for tok in set(orig_tokens) if tok not in chunk_tokens_set]
        if missing_tokens:
            warnings.append(
                {
                    "source": source,
                    "page": page,
                    "warning": (
                        f"Financial token(s) missing after chunking: {missing_tokens}"
                    ),
                }
            )

        for chunk_text in page_chunks:
            detected = detect_section_heading(chunk_text)
            if detected:
                active_section = detected
                doc_active_section[source] = active_section

            chunk_index = doc_chunk_counts.get(source, 0)
            doc_chunk_counts[source] = chunk_index + 1

            chunk_meta = create_chunk_metadata(
                record=record,
                chunk_index=chunk_index,
                section=active_section,
            )
            chunk_id = generate_chunk_id(
                source=source,
                page_information=chunk_meta["pages"],
                chunk_index=chunk_index,
                text=chunk_text,
            )

            if len(chunk_text) > cfg.max_chunk_size:
                warnings.append(
                    {
                        "source": source,
                        "page": page,
                        "chunk_id": chunk_id,
                        "warning": (
                            f"Chunk length ({len(chunk_text)}) exceeds max_chunk_size "
                            f"({cfg.max_chunk_size})."
                        ),
                    }
                )
            elif len(chunk_text) < cfg.min_chunk_size:
                warnings.append(
                    {
                        "source": source,
                        "page": page,
                        "chunk_id": chunk_id,
                        "warning": (
                            f"Chunk length ({len(chunk_text)}) is below min_chunk_size "
                            f"({cfg.min_chunk_size})."
                        ),
                    }
                )

            chunks.append(
                {
                    "chunk_id": chunk_id,
                    "text": chunk_text,
                    "metadata": chunk_meta,
                }
            )

    stats = {
        "input_page_count": len(records),
        "empty_page_count": empty_pages,
        "warnings": warnings,
        "errors": errors,
        "config": cfg.model_dump(),
    }
    return chunks, stats


def load_processed_pages(
    file_path: Path | str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load UTF-8 JSONL page records produced in Stage 3."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Processed pages JSONL not found: {path}")

    records: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    content = path.read_text(encoding="utf-8")
    for line_number, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            records.append(json.loads(stripped))
        except json.JSONDecodeError as exc:
            msg = f"Invalid JSON on line {line_number}: {exc}"
            logger.error(msg)
            errors.append(
                {
                    "line_number": line_number,
                    "source": path.name,
                    "page": None,
                    "error_type": "invalid_jsonl",
                    "message": msg,
                }
            )

    logger.info(
        "Loaded %d processed page record(s) from %s (%d parse error(s))",
        len(records),
        path,
        len(errors),
    )
    return records, errors


def save_chunks(chunks: list[dict[str, Any]], output_path: Path | str) -> Path:
    """Save chunk records as UTF-8 JSONL (one JSON object per line)."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8", newline="\n") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")
    logger.info("Saved %d chunk(s) to %s", len(chunks), out_file)
    return out_file


def generate_chunking_report(
    chunks: list[dict[str, Any]],
    report_path: Path | str,
    stats: dict[str, Any],
    load_errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate and persist ``chunking_report.json`` summarizing chunk metrics."""
    cfg = stats.get("config", ChunkingConfig().model_dump())
    lengths = [len(c["text"]) for c in chunks]
    chunks_per_doc: dict[str, int] = {}
    chunks_per_category: dict[str, int] = {}

    for chunk in chunks:
        meta = chunk["metadata"]
        chunks_per_doc[meta["source"]] = chunks_per_doc.get(meta["source"], 0) + 1
        chunks_per_category[meta["category"]] = (
            chunks_per_category.get(meta["category"], 0) + 1
        )

    small_count = sum(1 for length in lengths if length < cfg["min_chunk_size"])
    oversized_count = sum(1 for length in lengths if length > cfg["max_chunk_size"])
    all_errors = (load_errors or []) + stats.get("errors", [])
    warnings = stats.get("warnings", [])

    report: dict[str, Any] = {
        "total_input_pages": stats.get("input_page_count", 0),
        "total_chunks": len(chunks),
        "source_documents_processed": len(chunks_per_doc),
        "chunks_per_document": chunks_per_doc,
        "chunks_per_category": chunks_per_category,
        "average_chunk_length": round(sum(lengths) / len(lengths), 2) if lengths else 0.0,
        "min_chunk_length": min(lengths) if lengths else 0,
        "max_chunk_length": max(lengths) if lengths else 0,
        "configuration": cfg,
        "empty_input_pages": stats.get("empty_page_count", 0),
        "unusually_small_chunks": small_count,
        "chunks_exceeding_max_size": oversized_count,
        "warning_count": len(warnings),
        "error_count": len(all_errors),
        "warnings": warnings,
        "errors": all_errors,
    }

    out_file = Path(report_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with out_file.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)

    logger.info("Saved chunking report to %s", out_file)
    return report
