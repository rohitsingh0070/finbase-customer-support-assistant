# Production Deployment Guide

> **Note:** Deployment has **not** been executed automatically in this workspace. Follow these steps when deploying.

## Target Stack
- **Frontend:** Vercel or Netlify (`frontend/`)
- **Backend:** Render Web Service (`backend/`)
- **Database:** Neon PostgreSQL (pooled connection string)
- **Vector Store:** Existing ChromaDB persisted on a **Render Persistent Disk** mounted at `/data/chroma_db` (never ephemeral container storage!)
- **Original PDFs:** S3-compatible object storage (AWS S3 / Cloudflare R2 / Backblaze B2)
- **LLM:** Google Gemini API (`gemini-3.5-flash-lite`)

## 1. Backend on Render
- Root directory: `backend`
- Build command: `pip install -r requirements.txt` (add `boto3` if using S3)
- Pre-deploy / release command: `alembic upgrade head`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check path: `/api/health`
- Mount a **Persistent Disk** for ChromaDB (`backend/vector_store/chroma_db`).

Required environment variables:
```env
ENVIRONMENT=production
DATABASE_URL=postgresql://...neon.tech/neondb?sslmode=require
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.5-flash-lite
JWT_SECRET_KEY=<48+ random bytes>
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
COOKIE_SECURE=true
COOKIE_SAMESITE=none
CSRF_PROTECTION_ENABLED=true
FRONTEND_URL=https://your-frontend.vercel.app
CORS_ORIGINS=https://your-frontend.vercel.app
DOCUMENT_STORAGE_TYPE=s3
DOCUMENT_STORAGE_BUCKET=...
DOCUMENT_STORAGE_ACCESS_KEY=...
DOCUMENT_STORAGE_SECRET_KEY=...
DOCUMENT_STORAGE_ENDPOINT_URL=...
DOCUMENT_STORAGE_REGION=auto
```

## 2. Frontend on Vercel / Netlify
- Root directory: `frontend`
- Build command: `npm run build`
- Output directory: `dist`
- Environment variable:
  ```env
  VITE_API_BASE_URL=https://your-backend.onrender.com
  ```

## 3. Production Checklist
- Use HTTPS for both frontend and backend so `Secure` + `SameSite=None` cookies work across origins.
- Never put `DATABASE_URL`, `JWT_SECRET_KEY`, `GEMINI_API_KEY`, or S3 keys in frontend env vars.
- Run `alembic upgrade head` on every deploy.
- Verify `/api/health` reports `database_connected: true`, `vector_store_available: true`, and `llm_configured: true`.
