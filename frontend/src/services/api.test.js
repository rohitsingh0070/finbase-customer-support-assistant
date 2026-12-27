import assert from "node:assert/strict";
import test from "node:test";
import {
  ApiError,
  checkApiHealth,
  deleteConversation,
  fetchConversationHistory,
  sendChatMessage,
} from "./api.js";

function mockResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return body === null ? "" : JSON.stringify(body);
    },
  };
}

test("checkApiHealth returns dependency readiness from /api/health", async () => {
  const fetchImpl = async (url, opts) => {
    assert.ok(url.endsWith("/api/health"));
    assert.equal(opts.method, "GET");
    return mockResponse(200, {
      status: "healthy",
      application: "FinBase Customer Support Assistant",
      environment: "development",
      dependencies: { vector_store_available: true, llm_configured: false },
    });
  };
  const data = await checkApiHealth({ fetchImpl });
  assert.equal(data.dependencies.vector_store_available, true);
  assert.equal(data.dependencies.llm_configured, false);
});

test("sendChatMessage rejects empty or whitespace input before fetching", async () => {
  await assert.rejects(
    () => sendChatMessage("   ", null, { fetchImpl: () => { throw new Error("should not call"); } }),
    (err) => err instanceof ApiError && err.errorType === "validation_error"
  );
});

test("sendChatMessage posts question and conversation_id and parses citations", async () => {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, body: JSON.parse(opts.body) });
    return mockResponse(200, {
      conversation_id: "session_abc123",
      question: "What is the TDS threshold?",
      answer: "TDS is 10% [Source: sample_1.pdf, Page 2].",
      sources: [{ document: "sample_1.pdf", page: 2, section: "TDS", chunk_id: "c1" }],
      grounded: true,
      status: "success",
    });
  };

  const data = await sendChatMessage("What is the TDS threshold?", "session_abc123", { fetchImpl });
  assert.equal(calls.length, 1);
  assert.ok(calls[0].url.endsWith("/api/chat"));
  assert.equal(calls[0].body.conversation_id, "session_abc123");
  assert.equal(data.grounded, true);
  assert.equal(data.sources[0].document, "sample_1.pdf");
});

test("sendChatMessage maps 503 missing_credentials and 429 rate limits cleanly", async () => {
  await assert.rejects(
    () =>
      sendChatMessage("hi", null, {
        fetchImpl: async () =>
          mockResponse(503, {
            status: "error",
            error_type: "missing_credentials",
            message: "GEMINI_API_KEY missing",
          }),
      }),
    (err) => err instanceof ApiError && err.status === 503 && err.message.includes("not configured")
  );

  await assert.rejects(
    () =>
      sendChatMessage("hi", null, {
        fetchImpl: async () =>
          mockResponse(429, { status: "error", error_type: "rate_limit_error", message: "limit" }),
      }),
    (err) => err instanceof ApiError && err.status === 429 && err.errorType === "rate_limit_error"
  );
});

test("sendChatMessage handles network failures without crashing", async () => {
  await assert.rejects(
    () =>
      sendChatMessage("hi", null, {
        fetchImpl: async () => {
          throw new TypeError("Failed to fetch");
        },
      }),
    (err) => err instanceof ApiError && err.errorType === "network_error"
  );
});

test("fetchConversationHistory and deleteConversation call expected endpoints", async () => {
  const hist = await fetchConversationHistory("session_1", {
    fetchImpl: async (url, opts) => {
      assert.ok(url.endsWith("/api/chat/session_1/history"));
      assert.equal(opts.method, "GET");
      return mockResponse(200, {
        conversation_id: "session_1",
        messages: [{ role: "user", content: "hi" }],
        message_count: 1,
      });
    },
  });
  assert.equal(hist.message_count, 1);

  const del = await deleteConversation("session_1", {
    fetchImpl: async (url, opts) => {
      assert.ok(url.endsWith("/api/chat/session_1"));
      assert.equal(opts.method, "DELETE");
      return mockResponse(200, {
        conversation_id: "session_1",
        status: "deleted",
        message: "Cleared.",
      });
    },
  });
  assert.equal(del.status, "deleted");
});
