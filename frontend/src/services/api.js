const RAW_API_URL =
  import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000";

export const API_BASE_URL = RAW_API_URL.replace(/\/+$/, "");

const DEFAULT_TIMEOUT_MS = 60000;
const HEALTH_TIMEOUT_MS = 10000;
const UPLOAD_TIMEOUT_MS = 120000;
const CSRF_COOKIE_NAME = "finbase_csrf_token";

// In-memory CSRF token fallback (never stored in localStorage).
let memoryCsrfToken = null;

export function setCsrfToken(token) {
  memoryCsrfToken = token || null;
}

function readCsrfToken() {
  if (memoryCsrfToken) return memoryCsrfToken;
  if (typeof document === "undefined" || !document.cookie) return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${CSRF_COOKIE_NAME}=`));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

export class ApiError extends Error {
  constructor(message, { status = 0, errorType = "network_error" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.errorType = errorType;
  }
}

function mapFriendlyError(status, payload) {
  const errorType = payload?.error_type || "api_error";
  const serverMessage =
    typeof payload?.message === "string" && payload.message.trim()
      ? payload.message.trim()
      : null;

  if (status === 401) {
    return new ApiError(serverMessage || "Please sign in to continue.", {
      status,
      errorType: "unauthorized",
    });
  }
  if (status === 403) {
    return new ApiError(
      serverMessage || "You do not have permission to perform this action.",
      { status, errorType: "forbidden" }
    );
  }
  if (status === 404) {
    return new ApiError(
      serverMessage || "The requested resource was not found.",
      { status, errorType: "not_found" }
    );
  }
  if (status === 409) {
    return new ApiError(
      serverMessage || "This record already exists.",
      { status, errorType: "conflict" }
    );
  }
  if (status === 400 || status === 422) {
    return new ApiError(
      serverMessage || "Please check your input and try again.",
      { status, errorType: "validation_error" }
    );
  }
  if (status === 429) {
    return new ApiError(
      "The assistant is temporarily busy due to rate limits. Please try again shortly.",
      { status, errorType: "rate_limit_error" }
    );
  }
  if (status === 503) {
    return new ApiError(
      errorType === "missing_credentials"
        ? "The AI service is not configured on the backend yet. Please contact the administrator."
        : "The service is temporarily unavailable. Please try again shortly.",
      { status, errorType }
    );
  }
  if (status === 502 || status >= 500) {
    return new ApiError(
      "The FinBase support service encountered an error. Please try again in a moment.",
      { status, errorType }
    );
  }
  return new ApiError(
    serverMessage || "Unable to complete the request. Please try again.",
    { status, errorType }
  );
}

// Shared in-flight refresh promise so concurrent 401s don't race token rotation.
let refreshPromise = null;

async function trySilentRefresh(fetchImpl = fetch) {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const resp = await fetchImpl(`${API_BASE_URL}/api/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!resp.ok) return false;
      const text = await resp.text();
      const data = text ? JSON.parse(text) : null;
      if (data?.csrf_token) setCsrfToken(data.csrf_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

const SKIP_REFRESH_PATHS = new Set([
  "/api/auth/login",
  "/api/auth/register",
  "/api/auth/refresh",
  "/api/auth/logout",
]);

async function requestJson(
  path,
  {
    method = "GET",
    body = undefined,
    isFormData = false,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    fetchImpl = fetch,
    _retried = false,
  } = {}
) {
  const controller = new AbortController();
  const timeoutId = globalThis.setTimeout(() => controller.abort(), timeoutMs);

  const headers = {};
  const options = {
    method,
    headers,
    credentials: "include",
    signal: controller.signal,
  };

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = readCsrfToken();
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  if (body !== undefined) {
    if (isFormData) {
      options.body = body;
    } else {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
  }

  let response;
  try {
    response = await fetchImpl(`${API_BASE_URL}${path}`, options);
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new ApiError(
        "The request timed out. Please verify the backend is running and try again.",
        { status: 0, errorType: "timeout_error" }
      );
    }
    throw new ApiError(
      "Unable to reach the FinBase backend service. Please ensure the server is running.",
      { status: 0, errorType: "network_error" }
    );
  } finally {
    globalThis.clearTimeout(timeoutId);
  }

  if (response.headers?.get) {
    const rotatedCsrf = response.headers.get("X-CSRF-Token");
    if (rotatedCsrf) {
      setCsrfToken(rotatedCsrf);
    }
  }

  let data = null;
  try {
    const text = await response.text();
    data = text ? JSON.parse(text) : null;
  } catch {
    if (!response.ok) {
      throw mapFriendlyError(response.status, null);
    }
    throw new ApiError("Received an unexpected response from the server.", {
      status: response.status,
      errorType: "invalid_response",
    });
  }

  if (!response.ok) {
    if (
      response.status === 401 &&
      !_retried &&
      !SKIP_REFRESH_PATHS.has(path)
    ) {
      const refreshed = await trySilentRefresh(fetchImpl);
      if (refreshed) {
        return requestJson(path, {
          method,
          body,
          isFormData,
          timeoutMs,
          fetchImpl,
          _retried: true,
        });
      }
    }
    throw mapFriendlyError(response.status, data);
  }

  return data;
}

// Health
export async function checkApiHealth(options = {}) {
  return requestJson("/api/health", {
    method: "GET",
    timeoutMs: HEALTH_TIMEOUT_MS,
    ...options,
  });
}

// Authentication
export async function registerUser({ full_name, email, password }, options = {}) {
  const data = await requestJson("/api/auth/register", {
    method: "POST",
    body: { full_name, email, password },
    ...options,
  });
  setCsrfToken(data?.csrf_token);
  return data;
}

export async function loginUser({ email, password }, options = {}) {
  const data = await requestJson("/api/auth/login", {
    method: "POST",
    body: { email, password },
    ...options,
  });
  setCsrfToken(data?.csrf_token);
  return data;
}

export async function logoutUser(options = {}) {
  try {
    return await requestJson("/api/auth/logout", {
      method: "POST",
      ...options,
    });
  } finally {
    setCsrfToken(null);
  }
}

export async function fetchCurrentUser(options = {}) {
  return requestJson("/api/auth/me", { method: "GET", ...options });
}

export async function refreshAuthSession(options = {}) {
  const data = await requestJson("/api/auth/refresh", {
    method: "POST",
    ...options,
  });
  setCsrfToken(data?.csrf_token);
  return data;
}

// Conversations & Chat
export async function fetchConversations(options = {}) {
  return requestJson("/api/conversations", { method: "GET", ...options });
}

export async function sendChatMessage(question, conversationId = null, options = {}) {
  const trimmed = typeof question === "string" ? question.trim() : "";
  if (!trimmed) {
    throw new ApiError("Please enter a question before sending.", {
      status: 400,
      errorType: "validation_error",
    });
  }

  const payload = { question: trimmed };
  if (conversationId) {
    payload.conversation_id = conversationId;
  }

  const data = await requestJson("/api/chat", {
    method: "POST",
    body: payload,
    ...options,
  });

  if (!data || typeof data.answer !== "string" || !data.conversation_id) {
    throw new ApiError("Received an incomplete response from the assistant.", {
      status: 500,
      errorType: "invalid_response",
    });
  }

  return data;
}

export async function fetchConversationHistory(conversationId, options = {}) {
  if (!conversationId) {
    throw new ApiError("A conversation ID is required to load history.", {
      status: 400,
      errorType: "validation_error",
    });
  }
  return requestJson(`/api/chat/${encodeURIComponent(conversationId)}/history`, {
    method: "GET",
    ...options,
  });
}

export async function deleteConversation(conversationId, options = {}) {
  if (!conversationId) return null;
  return requestJson(`/api/chat/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
    ...options,
  });
}

// Admin Document Management
export async function fetchAdminDocuments(options = {}) {
  return requestJson("/api/admin/documents", { method: "GET", ...options });
}

export async function uploadAdminDocument(file, category = "uploaded_knowledge_base", options = {}) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("category", category);
  return requestJson("/api/admin/documents/upload", {
    method: "POST",
    body: formData,
    isFormData: true,
    timeoutMs: UPLOAD_TIMEOUT_MS,
    ...options,
  });
}

export async function deleteAdminDocument(documentId, options = {}) {
  return requestJson(`/api/admin/documents/${encodeURIComponent(documentId)}`, {
    method: "DELETE",
    ...options,
  });
}

export async function fetchAdminEvaluation(options = {}) {
  return requestJson("/api/admin/documents/evaluation", {
    method: "GET",
    ...options,
  });
}

// Admin Dashboard Analytics & Management
export async function fetchAdminOverview(options = {}) {
  return requestJson("/api/admin/overview", { method: "GET", ...options });
}

export async function fetchAdminUsers(params = {}, options = {}) {
  const qs = new URLSearchParams();
  if (params.search) qs.set("search", params.search);
  if (params.role) qs.set("role", params.role);
  if (params.is_active !== undefined && params.is_active !== "") qs.set("is_active", String(params.is_active));
  if (params.page) qs.set("page", String(params.page));
  if (params.page_size) qs.set("page_size", String(params.page_size));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return requestJson(`/api/admin/users${suffix}`, { method: "GET", ...options });
}

export async function updateAdminUser(userId, payload, options = {}) {
  return requestJson(`/api/admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    body: payload,
    ...options,
  });
}

export async function fetchAdminConversations(page = 1, pageSize = 20, options = {}) {
  return requestJson(`/api/admin/conversations?page=${page}&page_size=${pageSize}`, {
    method: "GET",
    ...options,
  });
}

export async function fetchEvaluationSummary(options = {}) {
  return requestJson("/api/admin/evaluation/summary", { method: "GET", ...options });
}

export async function triggerEvaluationRun(topK = 8, options = {}) {
  return requestJson(`/api/admin/evaluation/run?top_k=${topK}`, {
    method: "POST",
    ...options,
  });
}

export async function fetchEvaluationJobStatus(jobId, options = {}) {
  return requestJson(`/api/admin/evaluation/status/${encodeURIComponent(jobId)}`, {
    method: "GET",
    ...options,
  });
}

export async function fetchSystemHealth(verifyGemini = false, options = {}) {
  return requestJson(`/api/admin/system/health?verify_gemini=${verifyGemini ? "true" : "false"}`, {
    method: "GET",
    ...options,
  });
}
