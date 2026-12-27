/**
 * Displays a subtle typing indicator while waiting for the backend RAG response.
 */
function LoadingIndicator() {
  return (
    <div className="message message--assistant" role="status" aria-live="polite">
      <div className="message__avatar" aria-hidden="true">
        FB
      </div>
      <div className="message__bubble message__bubble--loading">
        <span className="typing-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        <span className="typing-label">Searching FinBase documents…</span>
      </div>
    </div>
  );
}

export default LoadingIndicator;
