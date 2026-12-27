import { useCallback, useEffect, useState } from "react";
import {
  fetchEvaluationJobStatus,
  fetchEvaluationSummary,
  triggerEvaluationRun,
} from "../../services/api.js";
import ErrorMessage from "../ErrorMessage.jsx";

function fmt(val) {
  if (val === null || val === undefined) return "Not evaluated";
  return typeof val === "number" ? val.toFixed(4) : String(val);
}

function MetricBarChart({ title, bars }) {
  return (
    <div className="chart-card">
      <h4 className="chart-card__title">{title}</h4>
      <div className="bar-chart">
        {bars.map((bar) => {
          const pct = typeof bar.value === "number" ? Math.max(0, Math.min(100, bar.value * 100)) : 0;
          return (
            <div key={bar.label} className="bar-chart__row">
              <span className="bar-chart__label">{bar.label}</span>
              <div className="bar-chart__track">
                <div className="bar-chart__fill" style={{ width: `${pct}%` }} />
              </div>
              <span className="bar-chart__val">{fmt(bar.value)}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function AdminEvaluation() {
  const [summary, setSummary] = useState(null);
  const [job, setJob] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchEvaluationSummary();
      setSummary(data);
      if (data.latest_job?.status === "running") {
        setJob(data.latest_job);
      }
    } catch (err) {
      setError(err?.message || "Failed to load evaluation reports.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  // Poll active background evaluation job until completion/failure.
  useEffect(() => {
    if (!job || job.status !== "running") return;
    const timer = window.setInterval(async () => {
      try {
        const updated = await fetchEvaluationJobStatus(job.job_id);
        setJob(updated);
        if (updated.status !== "running") {
          window.clearInterval(timer);
          await loadSummary();
        }
      } catch {
        window.clearInterval(timer);
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [job, loadSummary]);

  const handleRun = async () => {
    setError(null);
    try {
      const started = await triggerEvaluationRun(8);
      setJob(started);
    } catch (err) {
      setError(err?.message || "Failed to start evaluation.");
    }
  };

  if (loading) return <p className="admin-empty">Loading evaluation analytics...</p>;

  const ret = summary?.retrieval;
  const rag = summary?.rag;
  const isRunning = job?.status === "running";

  return (
    <div className="admin-section">
      <div className="admin-eval-header">
        <div>
          <p className="admin-meta-line">
            Model: <strong>{rag?.model_name || "—"}</strong> · Last evaluated:{" "}
            <strong>{rag?.evaluated_at_utc || ret?.evaluated_at_utc || "Never"}</strong>
          </p>
        </div>
        <button type="button" className="new-chat-btn upload-zone__btn" onClick={handleRun} disabled={isRunning}>
          {isRunning ? "Running Evaluation..." : "Run RAG Evaluation"}
        </button>
      </div>

      {summary?.warning && <div className="eval-warning">{summary.warning}</div>}
      {job?.status === "failed" && <div className="eval-warning">{job.error}</div>}
      <ErrorMessage message={error} onDismiss={() => setError(null)} />

      <h3 className="admin-subhead">Retrieval Metrics</h3>
      <div className="metric-grid">
        <div className="metric-card"><span className="metric-card__label">Source Match</span><strong className="metric-card__value">{fmt(ret?.expected_source_match_rate)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">No-Result Accuracy</span><strong className="metric-card__value">{fmt(ret?.no_result_accuracy)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Precision@5</span><strong className="metric-card__value">{fmt(ret?.precision_at_k)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Recall@5</span><strong className="metric-card__value">{fmt(ret?.recall_at_k)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">MRR</span><strong className="metric-card__value">{fmt(ret?.mrr)}</strong></div>
      </div>

      <h3 className="admin-subhead">RAG Answer Quality Metrics</h3>
      <div className="metric-grid">
        <div className="metric-card"><span className="metric-card__label">Answer Correctness</span><strong className="metric-card__value metric-card__value--sm">{fmt(rag?.answer_correctness)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Faithfulness (Auto)</span><strong className="metric-card__value">{fmt(rag?.faithfulness_rate)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Citation Validity</span><strong className="metric-card__value">{fmt(rag?.citation_validity_rate)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Source Attribution</span><strong className="metric-card__value">{fmt(rag?.source_attribution_accuracy)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Abstention Accuracy</span><strong className="metric-card__value">{fmt(rag?.abstention_accuracy ?? rag?.insufficient_context_accuracy)}</strong></div>
        <div className="metric-card"><span className="metric-card__label">Passed / Failed</span><strong className="metric-card__value">{rag ? `${rag.processed_questions} / ${rag.failed_questions}` : "—"}</strong></div>
      </div>

      <div className="charts-grid">
        <MetricBarChart
          title="Retrieval Metric Comparison"
          bars={[
            { label: "Source Match", value: ret?.expected_source_match_rate },
            { label: "No-Result Acc.", value: ret?.no_result_accuracy },
            { label: "Precision@5", value: ret?.precision_at_k },
            { label: "Recall@5", value: ret?.recall_at_k },
            { label: "MRR", value: ret?.mrr },
          ]}
        />
        <MetricBarChart
          title="RAG Quality Comparison"
          bars={[
            { label: "Faithfulness", value: rag?.faithfulness_rate },
            { label: "Citation Validity", value: rag?.citation_validity_rate },
            { label: "Source Attribution", value: rag?.source_attribution_accuracy },
            { label: "Abstention Acc.", value: rag?.abstention_accuracy ?? rag?.insufficient_context_accuracy },
          ]}
        />
      </div>
    </div>
  );
}

export default AdminEvaluation;
