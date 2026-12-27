import { useState } from "react";
import AdminDocumentsPage from "../AdminDocumentsPage.jsx";
import BrandLogo from "../BrandLogo.jsx";
import AdminEvaluation from "./AdminEvaluation.jsx";
import AdminOverview from "./AdminOverview.jsx";
import AdminUsers from "./AdminUsers.jsx";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "documents", label: "Document Management" },
];

function AdminDashboard({ user, onExitAdmin, onLogout }) {
  const [activeTab, setActiveTab] = useState("overview");
  const activeLabel = TABS.find((t) => t.id === activeTab)?.label || "Overview";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="sidebar__header">
          <BrandLogo />
        </div>
        <p className="sidebar__heading" style={{ marginTop: "0.5rem" }}>
          Admin Console
        </p>
        <nav className="sidebar__nav" aria-label="Admin navigation">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`sidebar__nav-btn ${activeTab === tab.id ? "sidebar__nav-btn--active" : ""}`}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="sidebar__footer sidebar__footer--profile">
          <button
            type="button"
            className="sidebar__nav-btn"
            style={{ width: "100%", marginBottom: "0.5rem" }}
            onClick={onExitAdmin}
          >
            ← Back to Chat
          </button>
          <div className="user-card">
            <div className="user-card__info">
              <span className="user-card__name">{user.full_name}</span>
              <span className="user-card__role">{user.role}</span>
            </div>
            <button type="button" className="user-card__logout" onClick={onLogout}>
              Logout
            </button>
          </div>
        </div>
      </aside>

      <div className="chat-layout">
        <header className="topbar">
          <div className="topbar__title-group">
            <span className="topbar__title">{activeLabel}</span>
            <span className="topbar__badge">Admin</span>
          </div>
        </header>

        <div className="admin-scroll">
          {activeTab === "overview" && (
            <>
              <AdminOverview />
              <div style={{ marginTop: "2.25rem" }}>
                <h2 className="admin-section-divider">RAG Evaluation</h2>
                <AdminEvaluation />
              </div>
            </>
          )}

          {activeTab === "documents" && (
            <>
              <AdminDocumentsPage />
              <div className="admin-section" style={{ marginTop: "2.25rem" }}>
                <h2 className="admin-section-divider">User Management</h2>
                <AdminUsers currentUserId={user.id} />
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default AdminDashboard;
