import { useState } from "react";
import AdminDashboard from "./components/admin/AdminDashboard.jsx";
import ChatInput from "./components/ChatInput.jsx";
import ChatSidebar from "./components/ChatSidebar.jsx";
import ChatWindow from "./components/ChatWindow.jsx";
import ErrorMessage from "./components/ErrorMessage.jsx";
import LoginPage from "./components/LoginPage.jsx";
import RegisterPage from "./components/RegisterPage.jsx";
import { useAuth } from "./hooks/useAuth.js";
import { useChat } from "./hooks/useChat.js";
import "./App.css";

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [authMode, setAuthMode] = useState("login");
  const [authNotice, setAuthNotice] = useState(null);
  const [activeView, setActiveView] = useState("chat");

  const { user, authLoading, login, register, logout } = useAuth();
  const handleRegister = async (fullName, email, password) => {
    await register(fullName, email, password);
    setAuthNotice("Account created successfully. Please sign in to continue.");
    setAuthMode("login");
  };
  const {
    messages,
    conversationId,
    conversations,
    isLoading,
    error,
    backendStatus,
    statusDetail,
    sendMessage,
    loadHistory,
    removeConversation,
    startNewChat,
    checkHealth,
    dismissError,
  } = useChat(Boolean(user));

  if (authLoading) {
    return (
      <div className="auth-page">
        <div className="auth-card auth-card--center">
          <p>Loading FinBase workspace...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    if (authMode === "register") {
      return (
        <RegisterPage
          onRegister={handleRegister}
          onSwitchToLogin={() => setAuthMode("login")}
        />
      );
    }
    return (
      <LoginPage
        onLogin={login}
        notice={authNotice}
        onDismissNotice={() => setAuthNotice(null)}
        onSwitchToRegister={() => {
          setAuthNotice(null);
          setAuthMode("register");
        }}
      />
    );
  }

  if (activeView === "admin" && user.role === "admin") {
    return (
      <AdminDashboard
        user={user}
        onExitAdmin={() => setActiveView("chat")}
        onLogout={logout}
      />
    );
  }

  return (
    <div className="app-shell">
      <ChatSidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onNewChat={startNewChat}
        conversationId={conversationId}
        conversations={conversations}
        onSelectConversation={loadHistory}
        onDeleteConversation={removeConversation}
        user={user}
        onLogout={logout}
        activeView="chat"
        onChangeView={setActiveView}
        backendStatus={backendStatus}
        statusDetail={statusDetail}
        onCheckHealth={checkHealth}
        isLoading={isLoading}
      />

      <div className="chat-layout">
        <header className="topbar">
          <button
            type="button"
            className="topbar__menu"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open menu"
          >
            ☰
          </button>
          <div className="topbar__title-group">
            <span className="topbar__title">FinBase Support Assistant</span>
            <span className="topbar__badge">AI-Powered</span>
          </div>
          {user.role === "admin" && (
            <button
              type="button"
              className="topbar__reset"
              onClick={() => setActiveView("admin")}
            >
              Admin Dashboard
            </button>
          )}
        </header>

        <ErrorMessage message={error} onDismiss={dismissError} />
        <ChatWindow
          messages={messages}
          isLoading={isLoading}
          onSelectPrompt={sendMessage}
        />
        <ChatInput
          onSend={sendMessage}
          isLoading={isLoading}
          canUpload={user.role === "admin"}
        />
      </div>
    </div>
  );
}

export default App;
