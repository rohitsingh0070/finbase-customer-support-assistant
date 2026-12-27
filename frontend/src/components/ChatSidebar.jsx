import { useEffect, useRef, useState } from "react";
import BrandLogo from "./BrandLogo.jsx";

const KNOWLEDGE_TOPICS = [
  "Fixed Deposits & Wealth",
  "Payments, UPI & Refunds",
  "Credit Cards",
  "Savings & Banking Ops",
  "Personal Loans",
  "KYC, Compliance & Security",
];

function DefaultAvatar() {
  return (
    <svg
      className="profile-trigger__avatar"
      width="36"
      height="36"
      viewBox="0 0 36 36"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <circle cx="18" cy="18" r="18" fill="#c4c4c4" />
      <circle cx="18" cy="13.5" r="5.5" fill="#828282" />
      <path
        d="M7.2 30.2C8.8 25.1 13 22 18 22C23 22 27.2 25.1 28.8 30.2C25.8 33.8 22.1 36 18 36C13.9 36 10.2 33.8 7.2 30.2Z"
        fill="#828282"
      />
    </svg>
  );
}

function ChatSidebar({
  isOpen,
  onClose,
  onNewChat,
  conversationId,
  conversations = [],
  onSelectConversation,
  onDeleteConversation,
  user,
  onLogout,
  activeView,
  onChangeView,
  isLoading,
}) {
  const [profileOpen, setProfileOpen] = useState(false);
  const profileRef = useRef(null);

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (profileRef.current && !profileRef.current.contains(event.target)) {
        setProfileOpen(false);
      }
    };
    if (profileOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [profileOpen]);

  return (
    <>
      {isOpen && (
        <div
          className="sidebar-backdrop"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside className={`sidebar ${isOpen ? "sidebar--open" : ""}`}>
        <div className="sidebar__header">
          <BrandLogo />
          <button
            type="button"
            className="sidebar__close"
            onClick={onClose}
            aria-label="Close sidebar"
          >
            ✕
          </button>
        </div>

        <button
          type="button"
          className="new-chat-btn new-chat-btn--spaced"
          onClick={() => {
            onNewChat();
            onChangeView("chat");
            onClose();
          }}
          disabled={isLoading}
        >
          + New Chat
        </button>

        {conversations.length > 0 && (
          <div className="sidebar__section sidebar__section--compact">
            <h2 className="sidebar__heading">Recent Conversations</h2>
            <ul className="history-list">
              {conversations.map((conv) => (
                <li
                  key={conv.id}
                  className={`history-item ${
                    conv.id === conversationId ? "history-item--active" : ""
                  }`}
                >
                  <button
                    type="button"
                    className="history-item__btn"
                    onClick={() => {
                      onSelectConversation(conv.id);
                      onChangeView("chat");
                      onClose();
                    }}
                    title={conv.title}
                  >
                    {conv.title}
                  </button>
                  <button
                    type="button"
                    className="history-item__del"
                    onClick={() => onDeleteConversation(conv.id)}
                    aria-label={`Delete conversation ${conv.title}`}
                  >
                    ✕
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="sidebar__section">
          <h2 className="sidebar__heading">Knowledge Topics</h2>
          <ul className="topic-list">
            {KNOWLEDGE_TOPICS.map((topic) => (
              <li key={topic} className="topic-list__item">
                {topic}
              </li>
            ))}
          </ul>
        </div>

        {user && (
          <div className="sidebar__footer sidebar__footer--profile" ref={profileRef}>
            {profileOpen && (
              <div className="profile-menu" role="menu">
                <button
                  type="button"
                  className="profile-menu__item"
                  role="menuitem"
                  onClick={() => {
                    setProfileOpen(false);
                    onLogout();
                  }}
                >
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                    <polyline points="16 17 21 12 16 7" />
                    <line x1="21" y1="12" x2="9" y2="12" />
                  </svg>
                  <span>Logout</span>
                </button>
              </div>
            )}

            <button
              type="button"
              className="profile-trigger"
              onClick={() => setProfileOpen((prev) => !prev)}
              aria-expanded={profileOpen}
              aria-haspopup="menu"
            >
              <DefaultAvatar />
              <span className="profile-trigger__name">{user.full_name}</span>
            </button>
          </div>
        )}
      </aside>
    </>
  );
}

export default ChatSidebar;
