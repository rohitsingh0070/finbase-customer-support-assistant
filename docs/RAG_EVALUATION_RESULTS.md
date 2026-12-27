# FinBase RAG Evaluation Results

**Last Live Evaluation (UTC):** `2026-12-27T10:56:49.142411+00:00`  
**LLM Model:** `gemini-3.5-flash-lite` (Google Gen AI SDK `google-genai`)  
**Embedding Model:** `sentence-transformers/all-MiniLM-L6-v2` (`384`-dim, L2-normalized, cosine)  
**Vector Store:** ChromaDB persistent collection `finbase_knowledge_base` (`845` chunks from 6 PDFs)

---

## 1. Retrieval Evaluation Results (`retrieval_report.json`)

| Metric | Value | Notes |
| --- | ---: | --- |
| Total questions | `8` | 6 in-scope across all 6 PDFs + 2 out-of-scope |
| Processed / Failed | `8 / 0` | Zero retrieval errors |
| Expected source match rate | **`1.0000`** | All 6 in-scope queries retrieved the expected PDF |
| No-result accuracy | **`1.0000`** | Both out-of-scope queries returned `below_threshold` (`max_distance=0.70`) |
| Precision@5 | `0.0667` | Single labeled `chunk_id` per query; repeated chunks on same topic rank nearby |
| Recall@5 | `0.3333` | Same reason as above |
| MRR | `0.2083` | Same reason as above |

---

## 2. Live RAG Evaluation Results (`rag_evaluation_report.json`)

**Configuration:** `top_k=8`, `model=gemini-3.5-flash-lite`, `methodology=live_gemini_and_deterministic_checks`

| Metric | Value | Type |
| --- | ---: | --- |
| Total questions | `8` | Actual run |
| Processed / Failed | `8 / 0` | Actual run |
| Grounded responses | `6` | Actual run |
| Insufficient-context responses | `2` | Actual run |
| **Faithfulness rate (auto)** | **`1.0000`** | Automated (0 unverified financial values, 0 unsupported inline citations) |
| **Citation validity rate** | **`1.0000`** | Automated (every citation traces to a retrieved `chunk_id` / `(source, page)`) |
| **Source attribution accuracy** | **`1.0000`** | Automated (6 / 6 in-scope queries matched expected PDF) |
| **Abstention accuracy** | **`0.5000`** | Automated (1 / 2 out-of-scope queries matched abstention status) |
| Answer correctness | `null` | **Requires manual human grading** (never fabricated automatically) |
| Retrieval-related failures | `0` | Actual run |
| LLM-related failures | `0` | Actual run |

### Per-Case Breakdown
| Case ID | Status | Grounded | Citations | Unverified Values | Expected Source Match / Abstention |
| --- | --- | :---: | ---: | ---: | --- |
| `rag_fd_tds` | `success` | Yes | 7 | 0 | Source match: `true` |
| `rag_upi_dispute` | `success` | Yes | 7 | 0 | Source match: `true` |
| `rag_cc_metal` | `insufficient_context` | No | 0 | 0 | Source match: `true` (flagged missing info honestly) |
| `rag_savings_transfers` | `success` | Yes | 7 | 0 | Source match: `true` |
| `rag_loans_eligibility` | `success` | Yes | 8 | 0 | Source match: `true` |
| `rag_kyc_dormancy` | `success` | Yes | 8 | 0 | Source match: `true` |
| `rag_oos_weather` | `no_relevant_results` | No | 0 | 0 | Abstention correct: `true` |
| `rag_oos_stock_tip` | `success` | Yes | 4 | 0 | Abstention correct: `false` |

---

## 3. Limitations
- Small evaluation dataset (8 questions); expand with more multi-chunk & adversarial questions for broader confidence.
- Automated `faithfulness_rate` verifies exact financial token presence and citation provenance, **not** nuanced semantic phrasing.
- `answer_correctness` is intentionally left `null` until manually reviewed against the source PDFs.
- Repeated policy passages in `sample_3.pdf` can crowd out Page 2 fee tables in top-`k` retrieval.

---

## 4. Reproduce the Evaluations
From the project root (`finbase-customer-support-assistant/`):

```powershell
# Retrieval evaluation
.\backend\venv\Scripts\python.exe backend\scripts\test_retrieval.py --evaluate

# Live Gemini RAG evaluation (requires GEMINI_API_KEY in backend/.env)
.\backend\venv\Scripts\python.exe backend\scripts\test_rag.py --evaluate --top-k 8
```
