/**
 * Dismissible inline error banner for API and validation errors.
 */
function ErrorMessage({ message, onDismiss }) {
  if (!message) return null;

  return (
    <div className="error-banner" role="alert">
      <span className="error-banner__text">{message}</span>
      {onDismiss && (
        <button
          type="button"
          className="error-banner__close"
          onClick={onDismiss}
          aria-label="Dismiss error"
        >
          ✕
        </button>
      )}
    </div>
  );
}

export default ErrorMessage;
