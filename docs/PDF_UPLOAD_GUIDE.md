# Admin PDF Upload & Document Management Guide

Only authenticated **administrators** (`role='admin'`) can upload, list, inspect, or delete knowledge-base PDFs.

## Endpoints
- `POST /api/admin/documents/upload` — multipart upload (`file`, optional `category`)
- `GET /api/admin/documents` — list uploaded PDFs & processing statuses
- `GET /api/admin/documents/{document_id}` — inspect one document
- `DELETE /api/admin/documents/{document_id}` — delete from ChromaDB, persistent storage, and PostgreSQL

## Processing Pipeline (Reuses Stages 2–6)
1. Admin auth + CSRF + extension + size + `%PDF-` magic header validation.
2. SHA-256 duplicate detection (`409 Conflict` if identical PDF already uploaded).
3. Persist original PDF to configured storage (`local` in dev, `s3` in production) — binaries are **not** stored inside Neon PostgreSQL.
4. Extract text (`extract_text_from_pdf`) → preprocess (`preprocess_all_pages`) → chunk (`chunk_document_pages`) → embed with existing `all-MiniLM-L6-v2` → upsert into existing `finbase_knowledge_base` ChromaDB collection with `document_id` metadata.
5. Status transitions: `pending` → `processing` → `completed` / `failed` / `deleting`. Partial ChromaDB chunks are cleaned up automatically on failure.

## Storage Configuration
**Development (default):**
```env
DOCUMENT_STORAGE_TYPE=local
DOCUMENT_LOCAL_DIR=backend/data/uploads
MAX_UPLOAD_SIZE_MB=20
```

**Production (S3-compatible: AWS S3, Cloudflare R2, Backblaze B2):**
```env
DOCUMENT_STORAGE_TYPE=s3
DOCUMENT_STORAGE_BUCKET=your-bucket-name
DOCUMENT_STORAGE_ACCESS_KEY=your-access-key
DOCUMENT_STORAGE_SECRET_KEY=your-secret-key
DOCUMENT_STORAGE_ENDPOINT_URL=https://...
DOCUMENT_STORAGE_REGION=auto
```
Install `boto3` when enabling S3 storage (`pip install boto3`).
