/**
 * Displays the live connectivity status of the FastAPI backend.
 */
function StatusIndicator({ status, message, onRetry }) {
  const isChecking = status === "checking";
  const isConnected = status === "connected";

  const label = isChecking
    ? "Checking backend connection..."
    : isConnected
      ? "Backend connected."
      : "Backend unavailable.";

  return (
    <section
      className={`status-card status-card--${status}`}
      aria-live="polite"
      aria-busy={isChecking}
    >
      <div className="status-card__row">
        <span className="status-card__dot" aria-hidden="true" />
        <span className="status-card__label">{label}</span>
        {!isChecking && (
          <button
            type="button"
            className="status-card__button"
            onClick={onRetry}
          >
            Check again
          </button>
        )}
      </div>
      {message && <p className="status-card__detail">{message}</p>}
    </section>
  );
}

export default StatusIndicator;
