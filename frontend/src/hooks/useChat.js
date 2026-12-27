import { useCallback, useEffect, useRef, useState } from "react";
import {
  checkApiHealth,
  deleteConversation,
  fetchConversationHistory,
  fetchConversations,
  sendChatMessage,
} from "../services/api.js";

/**
 * Manages FinBase chat state, PostgreSQL conversation list, history, reset,
 * and backend/DB health connectivity.
 */
export function useChat(authenticated = false) {
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(null);
  const [conversations, setConversations] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);
  const [backendStatus, setBackendStatus] = useState("checking");
  const [statusDetail, setStatusDetail] = useState("");
  const inFlightRef = useRef(false);

  const checkHealth = useCallback(async () => {
    setBackendStatus("checking");
    setStatusDetail("");
    try {
      const data = await checkApiHealth();
      const deps = data?.dependencies || {};
      const vectorReady = Boolean(deps.vector_store_available);
      const llmReady = Boolean(deps.llm_configured);
      const dbReady = Boolean(deps.database_connected);
      const dbConfigured = Boolean(deps.database_configured);

      if (vectorReady && (!dbConfigured || dbReady)) {
        setBackendStatus("connected");
        const parts = ["Vector store ready"];
        parts.push(llmReady ? "AI ready" : "AI key missing");
        parts.push(dbConfigured ? "DB connected" : "DB not configured");
        setStatusDetail(parts.join(" · "));
      } else {
        setBackendStatus("unavailable");
        setStatusDetail(
          dbConfigured && !dbReady
            ? "Database connection unavailable."
            : "Backend reachable, but knowledge base is unavailable."
        );
      }
    } catch {
      setBackendStatus("unavailable");
      setStatusDetail("Could not reach the FastAPI backend.");
    }
  }, []);

  const refreshConversations = useCallback(async () => {
    if (!authenticated) {
      setConversations([]);
      return;
    }
    try {
      const data = await fetchConversations();
      setConversations(Array.isArray(data?.conversations) ? data.conversations : []);
    } catch {
      // Keep sidebar non-blocking if history fetch fails transiently.
    }
  }, [authenticated]);

  useEffect(() => {
    checkHealth();
  }, [checkHealth]);

  useEffect(() => {
    if (authenticated) {
      refreshConversations();
    } else {
      setConversations([]);
      setMessages([]);
      setConversationId(null);
    }
  }, [authenticated, refreshConversations]);

  const sendMessage = useCallback(
    async (rawQuestion) => {
      const question = rawQuestion.trim();
      if (!question || inFlightRef.current) {
        return false;
      }

      inFlightRef.current = true;
      setError(null);
      setIsLoading(true);

      const userMessage = {
        id: `user-${Date.now()}`,
        role: "user",
        content: question,
      };
      setMessages((prev) => [...prev, userMessage]);

      try {
        const response = await sendChatMessage(question, conversationId);
        setConversationId(response.conversation_id);

        const assistantMessage = {
          id: `assistant-${Date.now()}`,
          role: "assistant",
          content: response.answer,
          sources: Array.isArray(response.sources) ? response.sources : [],
          grounded: Boolean(response.grounded),
          status: response.status || "success",
        };
        setMessages((prev) => [...prev, assistantMessage]);
        setConversations((prev) => {
          const exists = prev.some((c) => c.id === response.conversation_id);
          if (exists) {
            const target = prev.find((c) => c.id === response.conversation_id);
            const rest = prev.filter((c) => c.id !== response.conversation_id);
            return [{ ...target, updated_at: new Date().toISOString() }, ...rest];
          }
          return [
            {
              id: response.conversation_id,
              title: question.slice(0, 80),
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
            ...prev,
          ];
        });
        await refreshConversations();
        return true;
      } catch (err) {
        setError(
          err?.message || "Something went wrong while contacting FinBase support."
        );
        return false;
      } finally {
        setIsLoading(false);
        inFlightRef.current = false;
      }
    },
    [conversationId, refreshConversations]
  );

  const loadHistory = useCallback(async (targetId) => {
    if (!targetId) return;
    setError(null);
    setIsLoading(true);
    try {
      const data = await fetchConversationHistory(targetId);
      const hydrated = (data?.messages || []).map((msg, idx) => ({
        id: `hist-${idx}-${msg.role}`,
        role: msg.role,
        content: msg.content,
        sources: [],
        grounded: undefined,
        status: undefined,
      }));
      setConversationId(data.conversation_id);
      setMessages(hydrated);
    } catch (err) {
      setError(err?.message || "Unable to load conversation history.");
      if (err?.status === 404) {
        setConversationId(null);
        setMessages([]);
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  const removeConversation = useCallback(
    async (targetId) => {
      if (!targetId) return;
      setError(null);
      try {
        await deleteConversation(targetId);
        if (targetId === conversationId) {
          setMessages([]);
          setConversationId(null);
        }
        await refreshConversations();
      } catch (err) {
        setError(err?.message || "Failed to delete conversation.");
      }
    },
    [conversationId, refreshConversations]
  );

  const startNewChat = useCallback(() => {
    setError(null);
    setMessages([]);
    setConversationId(null);
  }, []);

  const dismissError = useCallback(() => setError(null), []);

  return {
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
  };
}
