import { useEffect, useState } from "react";
import { fetchAdminOverview } from "../../services/api.js";
import ErrorMessage from "../ErrorMessage.jsx";

function AdminOverview() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetchAdminOverview()
      .then((res) => active && setData(res))
      .catch((err) => active && setError(err?.message || "Failed to load overview."))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  if (loading) return <p className="admin-empty">Loading overview...</p>;

  const stats = data?.stats || {};
  const health = data?.health || {};

  return (
    <div className="admin-section">
      <ErrorMessage message={error} onDismiss={() => setError(null)} />
      <div className="metric-grid">
        <div className="metric-card">
          <span className="metric-card__label">Registered Users</span>
          <strong className="metric-card__value">{stats.total_users ?? 0}</strong>
          <span className="metric-card__sub">{stats.active_users ?? 0} active</span>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">Conversations</span>
          <strong className="metric-card__value">{stats.total_conversations ?? 0}</strong>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">Uploaded PDFs</span>
          <strong className="metric-card__value">{stats.total_documents ?? 0}</strong>
          <span className="metric-card__sub">
            {stats.completed_documents ?? 0} completed · {stats.failed_documents ?? 0} failed
          </span>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">ChromaDB Chunks</span>
          <strong className="metric-card__value">{stats.indexed_chunks ?? 0}</strong>
        </div>
      </div>

      <h3 className="admin-subhead">Service Status</h3>
      <div className="health-grid">
        <div className={`health-pill ${health.backend_api ? "health-pill--ok" : "health-pill--bad"}`}>
          FastAPI Backend: {health.backend_api ? "Healthy" : "Unavailable"}
        </div>
        <div className={`health-pill ${health.database_connected ? "health-pill--ok" : "health-pill--bad"}`}>
          Neon PostgreSQL: {health.database_connected ? "Connected" : "Disconnected"}
        </div>
        <div className={`health-pill ${health.chromadb_available ? "health-pill--ok" : "health-pill--bad"}`}>
          ChromaDB: {health.chromadb_available ? "Available" : "Unavailable"}
        </div>
        <div className={`health-pill ${health.gemini_configured ? "health-pill--ok" : "health-pill--bad"}`}>
          Gemini ({health.gemini_model || "unset"}): {health.gemini_configured ? "Configured" : "Missing key"}
        </div>
      </div>

      <p className="admin-meta-line">
        Last RAG evaluation:{" "}
        <strong>{data?.last_evaluation_at_utc || "Not evaluated yet"}</strong>
      </p>
    </div>
  );
}

export default AdminOverview;
