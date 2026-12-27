# Updated Architecture — FinBase AI-Powered Customer Support Assistant

```text
React + Vite Frontend (Auth, Chat, History, Admin Upload)
        │  HttpOnly Cookies + X-CSRF-Token (credentials: include)
        ▼
FastAPI Backend (Render)
 ├── /api/auth/*            → AuthService (bcrypt, JWT, revocable sessions)
 ├── /api/chat & /api/conversations → Per-user RAG chat & history
 ├── /api/admin/documents/* → Admin-only PDF upload, status & delete
 └── /api/health            → DB + ChromaDB + Gemini readiness
        │
        ├──► Neon PostgreSQL (Application Data)
        │     • users, user_sessions
        │     • conversations, messages
        │     • uploaded_documents (metadata + processing_status)
        │
        ├──► Existing ChromaDB (Persistent Vector Store)
        │     • finbase_knowledge_base (all-MiniLM-L6-v2, 384-dim, cosine)
        │     • Original 6 FinBase PDFs (845 chunks) + admin-uploaded PDF chunks
        │
        ├──► Persistent PDF Storage (Local dev / S3-compatible prod)
        │     • Original uploaded PDF files
        │
        └──► Google Gemini API (gemini-3.5-flash-lite)
              • Grounded answer generation with inline citations
```

## Separation of Concerns
- **Neon PostgreSQL** stores relational application state only (no PDF binaries, no embeddings).
- **ChromaDB** stores document chunks, embeddings, and retrieval metadata (`source`, `page`, `category`, `section`, `document_id`).
- **Object / Local Storage** stores the original uploaded PDF binaries.
- Conversation history provides **continuity only** — every answer triggers a fresh retrieval from ChromaDB.
