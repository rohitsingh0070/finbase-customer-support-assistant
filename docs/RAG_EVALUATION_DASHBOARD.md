# RAG Evaluation Dashboard Guide

The **RAG Evaluation** tab reads directly from the real JSON reports on disk — no hardcoded or simulated scores:
- `backend/evaluation/retrieval_report.json`
- `backend/evaluation/rag_evaluation_report.json`

## Metrics Displayed
### Retrieval Evaluation
- **Source Match:** fraction of in-scope queries retrieving the expected PDF.
- **No-Result Accuracy:** fraction of out-of-scope queries rejected below `max_distance`.
- **Precision@5 / Recall@5 / MRR:** computed from labeled `expected_chunk_ids`.

### RAG Answer Quality
- **Answer Correctness:** displays **`Not evaluated`** until manually reviewed against source PDFs.
- **Faithfulness (Auto):** fraction of grounded answers with zero unverified financial values and zero unsupported inline citations.
- **Citation Validity:** fraction of returned citations traceable to retrieved `chunk_id` / `(source, page)` pairs.
- **Source Attribution:** fraction of in-scope queries matching the expected source PDF.
- **Abstention Accuracy:** fraction of out-of-scope queries that abstained cleanly.

## Triggering Live Evaluations
Click **Run RAG Evaluation** (admin only) to invoke `POST /api/admin/evaluation/run`:
- Executes in a **background thread** so customer chat is never blocked.
- Prevents simultaneous duplicate runs (`409 Conflict`).
- Writes to temp files first and **replaces reports only after success** so a failed run never destroys previous valid reports.
- Displays clear warning banners whenever reports are missing or contain `missing_credentials` / LLM failures.
