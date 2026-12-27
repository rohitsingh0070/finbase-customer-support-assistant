import { useState } from "react";
import BrandLogo from "./BrandLogo.jsx";
import ErrorMessage from "./ErrorMessage.jsx";

function EyeIcon({ open }) {
  return open ? (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
      <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
      <line x1="1" y1="1" x2="23" y2="23" />
    </svg>
  ) : (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

export function AuthBrandPanel() {
  return (
    <aside className="auth-hero" aria-hidden="true">
      <div className="auth-hero__glow" />
      <div className="auth-hero__content">
        <div className="auth-hero__logo">
          <svg width="36" height="36" viewBox="0 0 32 32" fill="none">
            <rect width="32" height="32" rx="8" fill="#ffffff" fillOpacity="0.14" />
            <path d="M9 10H23V13.5H13V15.5H20.5V19H13V23H9V10Z" fill="#FFFFFF" />
            <rect x="19" y="20" width="4" height="3" rx="1" fill="#2BB673" />
          </svg>
          <span className="auth-hero__brandname">FinBase</span>
        </div>

        <span className="auth-hero__pill">AI-Powered Support</span>
        <h2 className="auth-hero__headline">
          Intelligent banking support, grounded in truth.
        </h2>
        <p className="auth-hero__desc">
          Get instant, accurate answers across fixed deposits, UPI payments,
          credit cards, loans, savings accounts, and KYC policies.
        </p>

        <ul className="auth-hero__features">
          <li>
            <span className="auth-hero__icon">✓</span>
            <div>
              <strong>Source-Cited Answers</strong>
              <span>Every claim links back to verified PDFs and page numbers.</span>
            </div>
          </li>
          <li>
            <span className="auth-hero__icon">₹</span>
            <div>
              <strong>Financial Precision</strong>
              <span>Exact interest rates, fees, limits, and timelines preserved.</span>
            </div>
          </li>
          <li>
            <span className="auth-hero__icon">🔒</span>
            <div>
              <strong>Private &amp; Secure</strong>
              <span>Protected HttpOnly sessions with per-user chat history.</span>
            </div>
          </li>
        </ul>

        <p className="auth-hero__foot">FinBase Knowledge Platform · Protected Access</p>
      </div>
    </aside>
  );
}

function LoginPage({ onLogin, onSwitchToRegister, notice, onDismissNotice }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    if (onDismissNotice) onDismissNotice();
    if (!email.trim() || !password) {
      setError("Please enter both your email and password.");
      return;
    }
    setSubmitting(true);
    try {
      await onLogin(email.trim(), password);
    } catch (err) {
      setError(err?.message || "Sign in failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-split">
      <AuthBrandPanel />

      <main className="auth-panel">
        <div className="auth-card auth-card--modern">
          <div className="auth-card__mobile-brand">
            <BrandLogo />
          </div>

          <h1 className="auth-card__title">Welcome back</h1>
          <p className="auth-card__lead">
            Sign in to continue to your FinBase support workspace.
          </p>

          {notice && <div className="success-banner">{notice}</div>}
          <ErrorMessage message={error} onDismiss={() => setError(null)} />

          <form className="auth-form" onSubmit={handleSubmit}>
            <label className="auth-field">
              <span>Email address</span>
              <input
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={submitting}
              />
            </label>

            <label className="auth-field">
              <span>Password</span>
              <div className="auth-password-wrap">
                <input
                  type={showPassword ? "text" : "password"}
                  required
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={submitting}
                />
                <button
                  type="button"
                  className="auth-eye-btn"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  <EyeIcon open={showPassword} />
                </button>
              </div>
            </label>

            <button type="submit" className="auth-submit auth-submit--modern" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="auth-card__footer">
            New to FinBase?{" "}
            <button type="button" className="auth-link" onClick={onSwitchToRegister}>
              Create an account
            </button>
          </p>
        </div>
      </main>
    </div>
  );
}

export default LoginPage;
