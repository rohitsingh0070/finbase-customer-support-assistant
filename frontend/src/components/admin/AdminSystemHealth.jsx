import { useCallback, useEffect, useState } from "react";
import { fetchSystemHealth } from "../../services/api.js";
import ErrorMessage from "../ErrorMessage.jsx";

function AdminSystemHealth() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [checkingGemini, setCheckingGemini] = useState(false);
  const [error, setError] = useState(null);

  const loadHealth = useCallback(async (verifyGemini = false) => {
    if (verifyGemini) setCheckingGemini(true);
    else setLoading(true);
    setError(null);
    try {
      const data = await fetchSystemHealth(verifyGemini);
      setHealth(data);
    } catch (err) {
      setError(err?.message || "Failed to fetch system health.");
    } finally {
      setLoading(false);
      setCheckingGemini(false);
    }
  }, []);

  useEffect(() => {
    loadHealth(false);
  }, [loadHealth]);

  if (loading) return <p className="admin-empty">Checking system health...</p>;

  return (
    <div className="admin-section">
      <div className="admin-eval-header">
        <p className="admin-meta-line">Live infrastructure readiness (no secrets exposed).</p>
        <button
          type="button"
          className="new-chat-btn upload-zone__btn"
          onClick={() => loadHealth(true)}
          disabled={checkingGemini}
        >
          {checkingGemini ? "Pinging Gemini..." : "Verify Gemini Connectivity"}
        </button>
      </div>
      <ErrorMessage message={error} onDismiss={() => setError(null)} />

      <div className="metric-grid">
        <div className="metric-card">
          <span className="metric-card__label">FastAPI Backend</span>
          <strong className="metric-card__value metric-card__value--sm">{health?.fastapi?.status || "unknown"}</strong>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">Neon PostgreSQL</span>
          <strong className="metric-card__value metric-card__value--sm">
            {health?.postgresql?.connected ? "Connected" : "Disconnected"}
          </strong>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">ChromaDB</span>
          <strong className="metric-card__value metric-card__value--sm">
            {health?.chromadb?.available ? `Available (${health.chromadb.chunk_count} chunks)` : "Unavailable"}
          </strong>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">PDF Storage</span>
          <strong className="metric-card__value metric-card__value--sm">
            {health?.storage?.available ? `Ready (${health.storage.type})` : "Unavailable"}
          </strong>
        </div>
        <div className="metric-card">
          <span className="metric-card__label">Gemini ({health?.gemini?.model})</span>
          <strong className="metric-card__value metric-card__value--sm">
            {health?.gemini?.reachable === true
              ? "Reachable"
              : health?.gemini?.reachable === false
                ? "Unreachable"
                : health?.gemini?.configured
                  ? "Configured (not pinged)"
                  : "Missing API key"}
          </strong>
        </div>
      </div>

      {health?.last_evaluation_warning && (
        <div className="eval-warning">{health.last_evaluation_warning}</div>
      )}
    </div>
  );
}

export default AdminSystemHealth;
