# Admin API Documentation

All endpoints under `/api/admin/*` require an authenticated **admin** (`role = 'admin'`). Mutating requests (`POST`, `PATCH`, `DELETE`) also require a valid `X-CSRF-Token` header when authenticating via HttpOnly cookies.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/admin/overview` | Live counts (users, conversations, docs, chunks) + service health |
| `GET` | `/api/admin/users` | Paginated user list (`search`, `role`, `is_active`, `page`, `page_size`) |
| `PATCH` | `/api/admin/users/{user_id}` | Update `role` or `is_active` (blocks self-deactivation / last admin demotion) |
| `GET` | `/api/admin/conversations` | Paginated conversation list with user display name & message count |
| `GET` | `/api/admin/documents` | List uploaded PDF documents & processing statuses |
| `POST` | `/api/admin/documents/upload` | Upload & ingest a PDF into ChromaDB (multipart `file`, optional `category`) |
| `GET` | `/api/admin/documents/{document_id}` | Inspect one uploaded document |
| `DELETE` | `/api/admin/documents/{document_id}` | Remove document from ChromaDB, storage, and PostgreSQL |
| `GET` | `/api/admin/evaluation/summary` | Combined retrieval & RAG reports + staleness warnings + latest job |
| `GET` | `/api/admin/evaluation/retrieval` | Latest `retrieval_report.json` |
| `GET` | `/api/admin/evaluation/rag` | Latest `rag_evaluation_report.json` |
| `POST` | `/api/admin/evaluation/run` | Start background live evaluation job (`202 Accepted`, `409` if running) |
| `GET` | `/api/admin/evaluation/status/{job_id}` | Poll running/finished evaluation job status |
| `GET` | `/api/admin/system/health` | Check FastAPI, PostgreSQL, ChromaDB, storage, and Gemini (`?verify_gemini=true`) |
