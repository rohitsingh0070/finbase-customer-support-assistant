# Neon PostgreSQL Setup Guide

FinBase uses **Neon PostgreSQL** as the primary application database for users, sessions, conversations, messages, and PDF upload metadata. **ChromaDB** remains completely separate for vector embeddings and semantic retrieval.

## 1. Create a Neon Project (Manual Step)
1. Sign in to [https://console.neon.tech](https://console.neon.tech).
2. Create a new project (e.g., `finbase-assistant`).
3. Choose the region closest to your Render backend deployment.
4. Copy the **pooled** PostgreSQL connection string (`postgresql://USER:PASSWORD@ep-...-pooler...neon.tech/neondb?sslmode=require`).

## 2. Configure `backend/.env`
```env
DATABASE_URL=postgresql://USER:PASSWORD@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require
```
`backend/app/database.py` automatically converts `postgresql://` / `postgres://` to `postgresql+psycopg://` (Psycopg 3) and enables `pool_pre_ping=True` and `pool_recycle=300` for Neon serverless pooling.

Never commit `backend/.env` or expose `DATABASE_URL` in React.

## 3. Run Alembic Migrations
From `finbase-customer-support-assistant/backend`:
```powershell
.\venv\Scripts\alembic.exe upgrade head
```

## 4. Tables Created (`0001_initial_schema`)
- `users` — accounts, bcrypt `password_hash`, `role` (`user`/`admin`), `is_active`
- `user_sessions` — SHA-256-hashed revocable refresh tokens, `expires_at`, `revoked_at`
- `conversations` — per-user chat threads (`id`, `user_id`, `title`, timestamps)
- `messages` — ordered user & assistant messages (`conversation_id`, `role`, `message_content`)
- `uploaded_documents` — PDF metadata, storage location, SHA-256 deduplication hash, `processing_status`, `chroma_document_id`

## 5. Verify Database Health
Check `GET /api/health`:
```json
{
  "dependencies": {
    "database_configured": true,
    "database_connected": true
  }
}
```
