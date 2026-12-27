# Stage 11 — QA, Evaluation, and Performance Report

**Project:** FinBase AI-Powered Customer Support Assistant  
**Scope:** End-to-end QA, regression testing, retrieval & RAG evaluation audit, and targeted performance optimization.

---

## 1. Test Execution Summary

| Suite | Type | Result |
| --- | --- | --- |
| Backend Pytest (Stages 1–9 + Stage 11 E2E QA) | Unit + local integration + mocked LLM | **57 / 57 passed** (`16.76 s`, 0 warnings) |
| Frontend `npm test` (`src/services/api.test.js`) | Unit (mocked `fetch`) | **6 / 6 passed** (`125.75 ms`) |
| Frontend `npm run build` | Production Vite build | **Passed** (`859 ms`, `158.41 kB` JS / `11.62 kB` CSS) |
| Live Gemini API generation | External live service | **Not executed** (`GEMINI_API_KEY` not configured in `backend/.env`) |
| Live interactive browser E2E click-through | Manual/browser UI | **Not executed** (requires running `:8000` and `:5173` locally in user's browser) |

---

## 2. Pipeline Artifact & Financial Integrity Verification

Verified via `tests/test_end_to_end_qa.py`:
- `backend/extracted/extracted_pages.jsonl`: **152** pages (6 PDFs)
- `backend/processed/processed_pages.jsonl`: **152** pages
- `backend/chunks/chunks.jsonl`: **845** unique, deterministic chunks
- `backend/embeddings/embeddings.jsonl`: **845** normalized `384`-dim vectors (`L2 norm = 1.000000`)
- `backend/vector_store/chroma_db` (`finbase_knowledge_base`): **845** stored records
- Financial token preservation (Stage 2 → Stage 4): **53 / 53** unique tokens (`%`, `T+N`, comma-formatted numbers) preserved with **0 missing tokens**.

---

## 3. Retrieval Evaluation Results (Real Local ChromaDB)

Source: `backend/evaluation/retrieval_report.json` (`top_k=5`, `max_distance=0.70`, `all-MiniLM-L6-v2`):
- Total questions: **8** (`6` in-scope across all 6 PDFs + `2` out-of-scope)
- Processed / Failed: **8 / 0**
- Expected source match rate: **1.0000** (`6 / 6`, all 5 top hits came from the expected PDF)
- No-result accuracy: **1.0000** (`2 / 2` out-of-scope queries returned `below_threshold`)
- Single-chunk label metrics (`expected_chunk_ids`, `k=5`): `Precision@5 = 0.0667`, `Recall@5 = 0.3333`, `MRR = 0.2083`

---

## 4. RAG Evaluation Results

Source: `backend/evaluation/rag_evaluation_report.json`:
- Total questions: **8** (`Processed: 8`, `Failed: 0`)
- Source attribution accuracy: **1.0000** (`6 / 6`)
- Retrieval-related failures: **0**
- LLM-related failures: **7** (`missing_credentials` — `GEMINI_API_KEY` not configured)
- Pre-LLM abstention (weather query): **1** (`no_relevant_results`)
- Live LLM citation validity / faithfulness: **Not verified** (requires `GEMINI_API_KEY`)
- Mocked unit-test citation validity & abstention checks: **Passed** (`test_rag_pipeline.py`)

---

## 5. Performance Optimization & Measurements

### Change Implemented
- Cached ChromaDB `PersistentClient` instances per resolved `persist_directory` in `backend/app/services/retrieval.py` (`_CLIENT_CACHE` + `clear_retrieval_cache()`). Previously, every query reopened the persistent database client.

### Measured Latency (Real `finbase_knowledge_base`, `top_k=5`)
- **Cold (uncached client init + query):** `367.65 ms`
- **Warm (cached client, avg of 10 queries):** **`5.28 ms`** (`min: 4.75 ms`, `max: 6.01 ms`)

### Previously Measured Pipeline Timings
- Stage 5 embedding generation (845 chunks, CPU, `batch_size=32`): `34.28 s` (`0.041 s/chunk`)
- Stage 6 ChromaDB ingestion (845 records, `batch_size=100`): `3.80 s` (first run), `3.38 s` (idempotent rerun)

---

## 6. Issues Discovered & Fixes

| Issue | Status |
| --- | --- |
| Repeated `PersistentClient` initialization per retrieval query | **Fixed** with `_CLIENT_CACHE` in `retrieval.py` (`367.65 ms` → `5.28 ms` warm avg) |
| Missing end-to-end consistency, prompt-injection, and follow-up isolation tests | **Fixed** — added `tests/test_end_to_end_qa.py` |
| Source PDF font encodes `₹` as `I` during PyMuPDF extraction (e.g., `I40,000`) | **Documented** (faithful extraction from original PDFs; never rewritten blindly) |
| 16 PDF pages contain flattened table layouts | **Documented** in Stage 2/3 reports for manual review |
| `GEMINI_API_KEY` absent in `backend/.env` | **Open configuration item** required for live Gemini answers |
| `import fitz` deprecation notice in PyMuPDF 1.28 | **Minor warning** (functional; can migrate to `import pymupdf` later) |

---

## 7. Remaining Limitations

- Live Gemini answer quality and semantic faithfulness cannot be graded until `GEMINI_API_KEY` is added to `backend/.env`.
- Conversation memory is in-memory only and resets when the FastAPI server restarts.
- Frontend unit tests cover the API service layer (`api.test.js`); full DOM/browser click-through tests remain manual unless a browser test framework (e.g., Playwright/Vitest) is added in a later stage.
