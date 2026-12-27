# FinBase AI-Powered Customer Support Assistant

**Stage 1: Project Foundation and Development Environment Setup**

## 1. Project Overview

FinBase is a fictional financial company. The goal of this project is to build an AI-Powered Customer Support Assistant using Retrieval-Augmented Generation (RAG) so users can ask questions about FinBase financial products and services and receive answers with source citations.

This repository currently contains **Stage 1 only**:
- A clean, modular FastAPI backend with configuration management, CORS, `/` and `/health` endpoints, and Pytest tests.
- A React + Vite frontend welcome screen that connects to the backend `/health` endpoint and displays connection status.
- Git ignore rules and environment variable templates.

> **Note:** PDF ingestion, embeddings, ChromaDB, LLM integration, and the chat interface are intentionally **not** implemented yet. They will be built in later stages.

---

## 2. Project Structure

```text
finbase-customer-support-assistant/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py            # FastAPI app entry point (/ and /health)
│   │   ├── config.py          # Environment-based configuration
│   │   ├── routes/
│   │   │   └── __init__.py    # Future API route modules
│   │   ├── services/
│   │   │   └── __init__.py    # Future RAG & business logic services
│   │   └── schemas/
│   │       └── __init__.py    # Future Pydantic request/response models
│   ├── data/                  # Future storage for knowledge-base PDFs
│   ├── vector_store/          # Future ChromaDB persistence directory
│   ├── requirements.txt       # Stage 1 Python dependencies
│   └── .env.example           # Example backend environment variables
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── BrandLogo.jsx
│   │   │   └── StatusIndicator.jsx
│   │   ├── App.jsx            # Welcome screen & backend health check
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   ├── .env.example           # Example frontend environment variables
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── tests/
│   └── test_main.py           # Pytest tests for / and /health
├── .gitignore
└── README.md
```

---

## 3. Technology Stack

**Backend**
- Python 3.11 (or compatible version)
- FastAPI
- Uvicorn
- Pydantic
- python-dotenv

**Frontend**
- React.js
- Vite
- JavaScript
- CSS

**Development & Testing**
- Git
- Pytest
- HTTPX

---

## 4. Prerequisites

Before running the project, make sure you have:
- **Python 3.11+** installed (`python --version`)
- **Node.js 18+** and **npm** installed (`node --version`, `npm --version`)
- **Git** installed (`git --version`)

---

## 5. Backend Installation (Windows PowerShell)

Open PowerShell and navigate into the project's `backend` folder:

```powershell
cd finbase-customer-support-assistant\backend
```

1. **Create a Python virtual environment** (keeps project packages isolated from your system Python):

```powershell
python -m venv venv
```

2. **Activate the virtual environment**:

```powershell
.\venv\Scripts\Activate.ps1
```

> If PowerShell blocks script execution, run this once for your current terminal session and retry:
> `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope Process`

3. **Install Stage 1 dependencies**:

```powershell
pip install -r requirements.txt
```

4. **Create your local `.env` file** from the example template:

```powershell
Copy-Item .env.example .env
```

---

## 6. Backend Run Instructions

With the virtual environment activated inside `backend/`:

```powershell
uvicorn app.main:app --reload
```

Or from the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\uvicorn.exe backend.app.main:app --reload
```

The backend API will run at:
- API Root: `http://localhost:8000/`
- Health Check: `http://localhost:8000/health`
- Interactive Docs (Swagger UI): `http://localhost:8000/docs`

---

## 7. Frontend Installation & Run Instructions

Open a **second** PowerShell terminal and navigate to `frontend/`:

```powershell
cd finbase-customer-support-assistant\frontend
```

1. **Install dependencies**:

```powershell
npm install
```

2. **Create your local `.env` file** from the example template:

```powershell
Copy-Item .env.example .env
```

3. **Start the Vite development server**:

```powershell
npm run dev
```

Open your browser at `http://localhost:5173`.

---

## 8. Environment Variables

### Backend (`backend/.env`)
Copied from `backend/.env.example`:
- `APP_NAME` — Display name for the FastAPI application (`FinBase Customer Support Assistant`).
- `ENVIRONMENT` — Current runtime environment (`development`).
- `APP_VERSION` — API version string (`0.1.0`).
- `CORS_ORIGINS` — Comma-separated list of allowed frontend origins (`http://localhost:5173`).

### Frontend (`frontend/.env`)
Copied from `frontend/.env.example`:
- `VITE_API_BASE_URL` — Base URL of the FastAPI backend (`http://localhost:8000`).

> **Security:** Never commit `.env` files or real API keys to Git. Both `.env` files are excluded by `.gitignore`.

---

## 9. How to Test Backend Connectivity

### Option A: Automated tests (Pytest)
From the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\pytest.exe -v
```

### Option B: Browser / PowerShell
With the backend running:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Expected response:

```json
{
  "status": "healthy",
  "application": "FinBase Customer Support Assistant",
  "environment": "development"
}
```

### Option C: From the React frontend
With **both** the backend (`:8000`) and frontend (`:5173`) running:
- Open `http://localhost:5173`.
- You should see **`Backend connected.`**
- If you stop the backend and click **Check again**, it will display **`Backend unavailable.`**

---

## 10. Stage 2 — PDF Loading and Text Extraction

Stage 2 extracts raw text from all six FinBase knowledge-base PDFs while preserving document metadata, one-based page numbers, and Unicode symbols (such as `₹`).

> **Scope:** Chunking, embeddings, ChromaDB, retrieval, OCR, LLM integration, and frontend chat are intentionally **not** implemented yet.

### Where to Place the Six PDFs

Place all six PDF files inside `backend/data/`:

| Filename | Category Metadata | Topic |
| --- | --- | --- |
| `sample_1.pdf` | `fixed_deposits_wealth` | Fixed Deposits & Wealth Products |
| `sample_2.pdf` | `payments_upi_refunds` | Payments, UPI & Refund Settlement |
| `sample_3.pdf` | `credit_cards` | Credit Cards |
| `sample_4.pdf` | `savings_banking_operations` | Savings Accounts & Banking Operations |
| `sample_5.pdf` | `personal_loans` | Personal Loans |
| `sample_6.pdf` | `kyc_compliance_security` | KYC, Compliance & Security |

### How Extraction Works

- `backend/app/services/document_loader.py` uses **PyMuPDF** (`pymupdf`) to open each PDF and iterate over every page using 1-based page numbers.
- Each page is kept as a separate JSON object (including empty pages) so no content is silently dropped.
- Raw text is preserved faithfully without aggressive rewriting or cleanup.
- Missing, invalid, corrupted, or password-protected PDFs are logged and recorded without stopping processing of valid PDFs.

### How to Run the Extraction Script

From the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\python.exe backend\scripts\extract_pdfs.py
```

The script exits with code `0` when all six expected PDFs are processed without errors, and a non-zero exit code if any file is missing or fails extraction.

### Output Files

Generated automatically inside `backend/extracted/`:
- `extracted_pages.jsonl` — UTF-8 JSON Lines file (one page record per line). Each record includes `text` and `metadata` (`source`, `page`, `category`, `char_count`).
- `extraction_report.json` — summary report with total/per-document page counts, character counts, empty/short pages (`< 50` chars), table layout warnings, missing files, and errors.

### How to Read the Extraction Report

- `complete`: `true` only when all 6 expected PDFs succeeded with zero errors.
- `empty_pages` / `short_pages`: pages with little or no text — review for possible scanned images needing OCR in a future stage.
- `table_warnings`: pages flagged heuristically for potential table formatting/alignment issues — verify rows and columns manually against the original PDF.
- `per_document_stats`: page counts, character totals, and empty/short page counts per file.

### Known Limitations

- **Table extraction:** Plain text extraction does not guarantee accurate table row/column alignment. Always verify flagged financial tables (rates, limits, fees) against the original PDFs.
- **Scanned PDFs / images:** OCR is not implemented in Stage 2; pages containing only scanned images will appear empty or very short and are flagged for review.
- **Encoding edge cases:** PDFs with custom/broken font encodings may produce unexpected characters; inspect `extraction_report.json` and sample pages whenever new PDFs are added.

---

## 11. Stage 3 — Text Cleaning and Preprocessing

Stage 3 cleans and normalizes the extracted page text from Stage 2 without altering financial figures, policy meaning, or document structure.

> **Scope:** Chunking, text splitters, embeddings, ChromaDB, retrieval, LLM integration, chat API, OCR, and React changes are intentionally **not** implemented yet.

### Extraction vs. Preprocessing

- **Stage 2 (Extraction):** Reads raw text page-by-page from PDFs into `backend/extracted/extracted_pages.jsonl`.
- **Stage 3 (Preprocessing):** Normalizes Unicode, removes clearly meaningless control/divider artifacts, cleans excess whitespace, preserves document structure, checks for financial-token drift, and keeps `original_text` alongside the cleaned `text`.

### Input and Output Files

- **Input (unchanged):** `backend/extracted/extracted_pages.jsonl`
- **Outputs:**
  - `backend/processed/processed_pages.jsonl` — one cleaned page record per line, containing `text`, `original_text`, and preserved `metadata` (`source`, `page`, `category`, plus `preprocessing` stats and warnings).
  - `backend/processed/preprocessing_report.json` — summary of input/processed counts, empty/warned pages, financial token mismatch count, transformations performed, per-document statistics, and errors.

### Cleaning Operations & Financial Safeguards

1. **Unicode normalization (`NFC`)** — non-destructive; preserves `₹`, currency, and math symbols.
2. **Artifact removal** — drops non-printable control characters and standalone decorative divider lines only.
3. **Whitespace cleaning** — removes trailing/excess spaces and collapses 3+ blank lines while keeping paragraph boundaries intact.
4. **Structure preservation** — keeps headings, subheadings, numbered lists, bullet items, FAQs, policy codes, and table values intact without guessing rewritten table layouts.
5. **Financial value safeguard** — compares key financial tokens (`₹` amounts, percentages, `T+N` timelines, comma-formatted numbers) between `original_text` and cleaned `text` and logs a warning if any differ.

### How to Run the Preprocessing Script

From the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\python.exe backend\scripts\preprocess_documents.py
```

The script exits with code `0` when all records process cleanly, and a non-zero exit code if the input file is missing, unreadable, or contains malformed/failed records.

### How to Run Tests

```powershell
.\backend\venv\Scripts\pytest.exe -v
```

### Known Limitations

- **Table alignment:** Flattened tables extracted from PDFs remain flagged for manual review; Stage 3 does not guess or rewrite tabular layouts.
- **No OCR:** Empty or scanned-image pages are preserved and reported rather than OCR-processed.

---

## 12. Stage 4 — Document Chunking and Metadata

Stage 4 splits the preprocessed page records from Stage 3 into smaller, coherent text chunks suitable for embedding and semantic search in upcoming RAG stages.

> **Scope:** Embeddings, Sentence Transformers, ChromaDB, vector search, LLM/Gemini integration, RAG chat endpoints, React UI changes, and deployment are intentionally **not** implemented yet.

### Why Chunking Matters for RAG

- LLMs and embedding models work best on focused, self-contained passages rather than entire 25-page PDFs.
- **Chunk size** (`700` characters default) keeps each chunk focused on a single concept or clause.
- **Chunk overlap** (`100` characters default) carries trailing context into the next chunk so ideas spanning boundaries are not lost.
- **Structure-aware splitting** prioritizes paragraph breaks, newlines, sentence boundaries, and spaces before ever splitting characters, keeping FAQ Q&A pairs, headings, lists, and financial values intact.

### Output Files

Generated inside `backend/chunks/`:
- `chunks.jsonl` — UTF-8 JSON Lines file (one chunk record per line).
- `chunking_report.json` — summary metrics (total pages, total chunks, per-document/category counts, average/min/max lengths, config, warnings, errors).

### Metadata Attached to Every Chunk

- `chunk_id` — deterministic SHA-256-based unique ID (stable across repeated runs).
- `text` — chunk content (preserving exact financial figures, symbols, dates, and policy codes).
- `metadata`:
  - `source`: original PDF filename
  - `category`: document category
  - `page`, `page_start`, `page_end`, `pages`: full page provenance
  - `chunk_index`: sequential index within the source document
  - `section`: detected section heading (carried forward within each document when available)

### How to Run the Chunking Script

From the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\python.exe backend\scripts\chunk_documents.py
```

### How to Run Tests

```powershell
.\backend\venv\Scripts\pytest.exe -v
```

---

## 13. Stage 5 — Text Embeddings Generation

Stage 5 converts the document chunks from Stage 4 into numerical vector embeddings using a pretrained Sentence Transformers model and saves them in reusable UTF-8 JSONL format.

> **Scope:** Vector databases (ChromaDB/FAISS), semantic search, retrieval, query embedding APIs, LLM/Gemini integration, RAG chat endpoints, React UI changes, and deployment are intentionally **not** implemented yet.

### What Embeddings Are & Why RAG Needs Them

- An **embedding** is a fixed-length list of floating-point numbers representing the semantic meaning of a text chunk.
- Later stages will compare a customer question's embedding against chunk embeddings (using **cosine similarity**) to find the most relevant FinBase policy sections.

### Model & Configuration

- **Model:** `sentence-transformers/all-MiniLM-L6-v2` (CPU by default, loaded once per execution)
- **Batch size:** `32` (processes chunks in batches to manage memory)
- **Normalization:** `true` (L2-normalized vectors for cosine similarity)
- **Input (unchanged):** `backend/chunks/chunks.jsonl`

### Output Files

Generated inside `backend/embeddings/`:
- `embeddings.jsonl` — UTF-8 JSON Lines file where each record keeps `chunk_id`, exact `text`, exact `metadata`, and the numeric `embedding` array.
- `embedding_report.json` — counts, per-document totals, dimension, batch size, device, timing, warnings, and errors.
- `model_info.json` — model name, library version, embedding dimension, intended distance metric (`cosine`), normalization setting, device, and timestamp.

### How to Execute Stage 5

From the project root (`finbase-customer-support-assistant/`):

```powershell
.\backend\venv\Scripts\python.exe backend\scripts\generate_embeddings.py
```

### How to Run Tests

```powershell
.\backend\venv\Scripts\pytest.exe -v
```

---

## 14. Stage 6 — Vector Database Setup and Storage (ChromaDB)

Stage 6 stores the Stage 5 embeddings, original chunk text, deterministic chunk IDs, and metadata in a persistent **ChromaDB** vector database.

> **Scope:** Query embedding generation, advanced/hybrid retrieval, reranking, context assembly, LLM/Gemini integration, RAG chat endpoints, conversation memory, React UI changes, and deployment are intentionally **not** implemented yet.

### Why ChromaDB Is Used

- A **vector database** indexes numerical embeddings so similar chunks can be found quickly by distance/similarity.
- `chromadb.PersistentClient` saves data to disk at `backend/vector_store/chroma_db/` so the index survives restarts.
- Collection name: `finbase_knowledge_base` with **cosine** distance (`hnsw:space: cosine`), matching the normalized Stage 5 embeddings.
- `.gitignore` already excludes `backend/vector_store/*` so the generated database is not committed to Git.

### Duplicate Prevention & Safe Rebuilding

- Deterministic `chunk_id` values from Stage 4 are used as ChromaDB record IDs.
- Normal ingestion uses `upsert` in batches (`batch_size=100`), so running it multiple times never creates duplicate records.
- Rebuilding the collection requires the explicit `--rebuild` flag.

### How to Execute Ingestion & Rebuild

From the project root (`finbase-customer-support-assistant/`):

```powershell
# Normal (idempotent upsert) ingestion
.\backend\venv\Scripts\python.exe backend\scripts\ingest_vector_store.py

# Explicit full collection rebuild
.\backend\venv\Scripts\python.exe backend\scripts\ingest_vector_store.py --rebuild
```

### Outputs

- Persistent database: `backend/vector_store/chroma_db/`
- Ingestion report: `backend/vector_store/vector_store_report.json`

### How to Run Tests

```powershell
.\backend\venv\Scripts\pytest.exe -v
```

---

## 15. Stage 7 — Semantic Search and Document Retrieval

Stage 7 implements query embedding generation, semantic vector search over the persistent ChromaDB knowledge base, metadata filtering, relevance threshold handling, and retrieval evaluation.

> **Scope:** LLM/Gemini response generation, RAG answer synthesis, prompt construction, conversation memory, FastAPI chat endpoints, React UI changes, and deployment are intentionally **not** implemented yet.

### How It Works

1. Customer questions are validated (non-empty, string, within `max_query_length=1000`).
2. `backend/app/services/query_embedding.py` embeds the query using the **exact same model and normalization** as Stage 5 (`sentence-transformers/all-MiniLM-L6-v2`, `384`-dim, L2-normalized, CPU, cached once per process).
3. `backend/app/services/retrieval.py` searches the existing `finbase_knowledge_base` ChromaDB collection using cosine distance (`similarity_score = 1.0 - distance`).
4. Results are optionally filtered by `category` (slug or display name) and/or `source` PDF filename.
5. Chunks exceeding `max_distance` (`0.70` default) are rejected; the response clearly distinguishes `no_results` from `below_threshold`.

### Commands

From the project root (`finbase-customer-support-assistant/`):

```powershell
# Run a single semantic search query
.\backend\venv\Scripts\python.exe backend\scripts\test_retrieval.py --query "What are the free ATM cash withdrawal limits?"

# Filter by category or source
.\backend\venv\Scripts\python.exe backend\scripts\test_retrieval.py --query "What is the TDS threshold?" --category fixed_deposits_wealth --top-k 3

# Run the evaluation dataset and generate retrieval_report.json
.\backend\venv\Scripts\python.exe backend\scripts\test_retrieval.py --evaluate

# Run all Stage 1–7 tests
.\backend\venv\Scripts\pytest.exe -v
```

### Evaluation Artifacts

- Test cases: `backend/evaluation/retrieval_test_cases.json`
- Report: `backend/evaluation/retrieval_report.json`

---

## 16. Stage 8 — RAG Pipeline and Grounded LLM Response Generation

Stage 8 connects the Stage 7 semantic retrieval service to the **Google Gemini API** (using the official `google-genai` SDK) to generate grounded customer-support answers with source citations.

> **Scope:** FastAPI customer chat endpoints, authentication, conversation history/memory, React UI integration, deployment, and live banking transactions are intentionally **not** implemented yet.

### How the RAG Pipeline Works

1. Validates the customer question (non-empty string, within `max_query_length`).
2. Calls Stage 7 `retrieve_relevant_chunks()` over the persistent ChromaDB collection.
3. Stops immediately (without calling the LLM) when no relevant chunks meet the relevance threshold.
4. Builds a deduplicated, size-bounded context (`max_context_chars=6000`) keeping complete chunks verbatim.
5. Sends the grounded system instruction (`backend/app/prompts/rag_prompt.py`), reference context, and question to Gemini (`backend/app/services/llm_service.py`).
6. Returns structured JSON containing `answer`, verified `citations` (`[Source: <file>, Page <page>]`), `retrieved_chunks`, `status` (`success`, `insufficient_context`, `no_relevant_results`, `llm_error`, `validation_error`), and `grounded`.

### Gemini Credentials Configuration

Copy `backend/.env.example` to `backend/.env` and set your real API key locally (never commit `.env`):

```env
GEMINI_API_KEY=your_real_api_key
GEMINI_MODEL=gemini-2.5-flash
LLM_TEMPERATURE=0.2
LLM_MAX_OUTPUT_TOKENS=1024
```

### Commands

From the project root (`finbase-customer-support-assistant/`):

```powershell
# Ask a single question (requires GEMINI_API_KEY in backend/.env)
.\backend\venv\Scripts\python.exe backend\scripts\test_rag.py --question "What is the TDS threshold for fixed deposits?"

# Run the evaluation dataset and generate rag_evaluation_report.json
.\backend\venv\Scripts\python.exe backend\scripts\test_rag.py --evaluate

# Run all Stage 1–8 tests
.\backend\venv\Scripts\pytest.exe -v
```

---

## 17. Stage 9 — FastAPI Backend Development

Stage 9 exposes the existing Stage 8 RAG pipeline through production-structured FastAPI endpoints with Pydantic validation, lightweight in-memory conversation history, follow-up question resolution, CORS, and consistent error responses.

> **Note:** Conversation memory is stored **in RAM only** (`backend/app/services/conversation_memory.py`) and is cleared when the backend restarts. It is used solely to resolve follow-up references — never as an alternative source of financial facts.

### Available Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Root welcome endpoint |
| `GET` | `/health` | Basic backend health check |
| `GET` | `/api/health` | Detailed health check with dependency readiness (`vector_store_available`, `llm_configured`) |
| `POST` | `/api/chat` | Submit a question (`question`, optional `conversation_id`) and receive a grounded RAG answer + citations |
| `GET` | `/api/chat/{conversation_id}/history` | Retrieve stored in-memory messages for a conversation |
| `DELETE` | `/api/chat/{conversation_id}` | Reset (delete) a conversation from memory |

Interactive API documentation:
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

### Example Chat Request & Response

**Request (`POST /api/chat`):**
```json
{
  "question": "What are the available fixed deposit options?",
  "conversation_id": "session_001"
}
```

**Response:**
```json
{
  "conversation_id": "session_001",
  "question": "What are the available fixed deposit options?",
  "answer": "...",
  "sources": [
    {
      "document": "sample_1.pdf",
      "section": "Section 1: Overview",
      "page": 1,
      "chunk_id": "sample_1_c0000_..."
    }
  ],
  "grounded": true,
  "status": "success"
}
```

### Starting the Backend

```powershell
cd finbase-customer-support-assistant\backend
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

### Running All Tests

```powershell
cd finbase-customer-support-assistant
.\backend\venv\Scripts\pytest.exe -v
```

---

## 18. Stage 10 — React Frontend Development and FastAPI Integration

Stage 10 builds the responsive FinBase AI-Powered Customer Support chat interface connected to the Stage 9 FastAPI backend.

> **Scope:** Deployment, GitHub publishing, authentication, persistent conversation DBs, and live banking transactions are intentionally **not** implemented yet.

### Frontend Features

- FinBase branding, responsive sidebar (with mobile drawer), **New Chat** / reset action, and live backend status (`GET /api/health`).
- Welcome screen with 6 generic starter prompts covering all FinBase knowledge categories.
- User & assistant message bubbles with Enter-to-send, Shift+Enter newline, duplicate-submission lock, typing/loading indicator, and smart auto-scroll.
- Grounding indicator (`Grounded in FinBase docs` / `Insufficient document context`) and expandable source citations (`document`, `page`, `section`).
- Conversation continuity using backend-issued `conversation_id` and reset via `DELETE /api/chat/{conversation_id}`.
- Friendly error banner for network, timeout, validation, rate limit, missing credentials, and server errors (never exposes secrets or stack traces).

### Frontend Folder Structure

```text
frontend/src/
├── components/
│   ├── BrandLogo.jsx
│   ├── ChatInput.jsx
│   ├── ChatMessage.jsx
│   ├── ChatSidebar.jsx
│   ├── ChatWindow.jsx
│   ├── ErrorMessage.jsx
│   ├── LoadingIndicator.jsx
│   ├── SourceCitations.jsx
│   └── StatusIndicator.jsx
├── hooks/
│   └── useChat.js
├── services/
│   ├── api.js
│   └── api.test.js
├── App.css
├── App.jsx
├── index.css
└── main.jsx
```

### Environment Variables (`frontend/.env`)

Copy `frontend/.env.example` to `frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

### Commands

**Terminal 1 — FastAPI backend:**
```powershell
cd finbase-customer-support-assistant\backend
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

**Terminal 2 — React frontend:**
```powershell
cd finbase-customer-support-assistant\frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open `http://localhost:5173`.

**Run frontend tests & production build:**
```powershell
cd finbase-customer-support-assistant\frontend
npm test
npm run build
```

---

## 19. Stage 11 — Testing, QA & Performance Optimization

See [docs/STAGE_11_QA_REPORT.md](docs/STAGE_11_QA_REPORT.md) for full measured results, optimization notes, issues, and limitations.

### Commands

From the project root (`finbase-customer-support-assistant/`):

```powershell
# All backend unit, integration & E2E QA tests (Stages 1–11)
.\backend\venv\Scripts\pytest.exe -v

# Retrieval evaluation (Stage 7)
.\backend\venv\Scripts\python.exe backend\scripts\test_retrieval.py --evaluate

# RAG evaluation (Stage 8 — requires GEMINI_API_KEY for live answers)
.\backend\venv\Scripts\python.exe backend\scripts\test_rag.py --evaluate

# Frontend API unit tests & production build
cd frontend
npm test
npm run build
```

### Environment Requirements

- Python `3.11+` with `backend/venv` activated and `backend/requirements.txt` installed.
- Node.js `18+` with `frontend/node_modules` installed.
- Real `GEMINI_API_KEY` in `backend/.env` only when running live Gemini generation.

---

## 20. Neon PostgreSQL, Authentication & Admin PDF Upload

The application now integrates **Neon PostgreSQL** (via SQLAlchemy 2.x, Psycopg 3, and Alembic), **cookie-based JWT + revocable refresh sessions + CSRF authentication**, **per-user persistent conversation history**, and **admin-only PDF upload into the existing ChromaDB knowledge base**.

Detailed guides:
- [docs/NEON_DATABASE_SETUP.md](docs/NEON_DATABASE_SETUP.md)
- [docs/AUTHENTICATION_GUIDE.md](docs/AUTHENTICATION_GUIDE.md)
- [docs/PDF_UPLOAD_GUIDE.md](docs/PDF_UPLOAD_GUIDE.md)
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
- [docs/UPDATED_ARCHITECTURE.md](docs/UPDATED_ARCHITECTURE.md)

### Local Migration Command
```powershell
cd backend
.\venv\Scripts\alembic.exe upgrade head
```
*(Requires `DATABASE_URL` and `JWT_SECRET_KEY` configured in `backend/.env`.)*

---

## 21. Live RAG Evaluation Results

Live evaluations executed against the real ChromaDB collection (`845` chunks) and **`gemini-3.5-flash-lite`** (`top_k=8`, `0` LLM failures, `0` retrieval failures):

- **Full documentation:** [docs/RAG_EVALUATION_RESULTS.md](docs/RAG_EVALUATION_RESULTS.md)
- **Retrieval report:** [backend/evaluation/retrieval_report.json](backend/evaluation/retrieval_report.json) — Source match rate `1.0`, no-result accuracy `1.0`, `Precision@5=0.0667`, `Recall@5=0.3333`, `MRR=0.2083`
- **RAG report:** [backend/evaluation/rag_evaluation_report.json](backend/evaluation/rag_evaluation_report.json) — Faithfulness (auto) `1.0`, citation validity `1.0`, source attribution `1.0`, abstention accuracy `0.5`, answer correctness `null` (manual review required)

---

## 22. Admin Dashboard & Evaluation Analytics

Administrators (`role='admin'`) can open the separate **Admin Dashboard** from the profile dropdown menu at the bottom of the sidebar. It includes:
- **Overview**, **User Management**, **Document Management**, **Conversations**, **RAG Evaluation** (with charts and **Run RAG Evaluation** background job), and **System Health** (with live Gemini connectivity ping).

Documentation:
- [docs/ADMIN_DASHBOARD.md](docs/ADMIN_DASHBOARD.md)
- [docs/RAG_EVALUATION_DASHBOARD.md](docs/RAG_EVALUATION_DASHBOARD.md)
- [docs/ADMIN_API_DOCUMENTATION.md](docs/ADMIN_API_DOCUMENTATION.md)

### Bootstrap an Admin Account
```powershell
cd backend
.\venv\Scripts\python.exe scripts\create_admin.py
```
