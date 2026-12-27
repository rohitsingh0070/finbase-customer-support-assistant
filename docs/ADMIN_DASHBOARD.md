# FinBase Admin Dashboard Guide

The **Admin Dashboard** is a separate, role-protected workspace inside the FinBase React app for managing users, PDF documents, conversations, RAG evaluations, and system health.

## Accessing the Admin Dashboard
1. Sign in with an account that has `role = 'admin'`.
2. Click your **profile** at the bottom of the customer chat sidebar.
3. Click **Admin Dashboard**.
4. Regular users (`role = 'user'`) cannot see the entry point and are blocked (`403 Forbidden`) at every `/api/admin/*` backend endpoint.

## Bootstrapping an Admin Account (No Hardcoded Passwords)
From `backend/`:
```powershell
.\venv\Scripts\python.exe scripts\create_admin.py
```
Enter the email (and name/password if creating a new account). Existing users are promoted to `role='admin'`.

## Dashboard Sections
- **Overview:** live database counts, indexed ChromaDB chunks, service readiness pills, and last RAG evaluation timestamp.
- **User Management:** search, filter by role/status, paginate, promote/demote roles, and activate/deactivate accounts (prevents self-deactivation and removing the last active admin).
- **Document Management:** drag-and-drop PDF upload, processing status, chunk/page counts, and delete (removes from ChromaDB, persistent storage, and PostgreSQL).
- **Conversations:** paginated overview of stored conversations and message counts.
- **RAG Evaluation:** live metrics from JSON reports, comparison bar charts, stale/error warnings, and **Run RAG Evaluation** background job button.
- **System Health:** FastAPI, Neon PostgreSQL, ChromaDB, PDF storage, and optional live Gemini connectivity ping.
