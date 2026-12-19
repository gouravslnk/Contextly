const TOKEN_KEY = "contextly_access_token";
const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

export function apiUrl(path) {
  return path.startsWith("http") ? path : `${API_BASE}${path}`;
}

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore storage failures */
  }
}

async function apiFetch(url, options = {}) {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(apiUrl(url), { ...options, headers, credentials: "include" });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const payload = await res.json();
      detail = typeof payload.detail === "string" ? payload.detail : detail;
    } catch {
      /* ignore non-JSON body */
    }
    if (res.status === 401) setToken(null);
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  // Auth
  register: (body) => apiFetch("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body) => apiFetch("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
  logout: () => apiFetch("/api/auth/logout", { method: "POST" }).finally(() => setToken(null)),
  me: () => apiFetch("/api/auth/me"),

  // Collections
  getCollections: () => apiFetch("/api/collections"),
  createCollection: (body) => apiFetch("/api/collections", { method: "POST", body: JSON.stringify(body) }),
  updateCollection: (id, body) => apiFetch(`/api/collections/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteCollection: (id) => apiFetch(`/api/collections/${id}`, { method: "DELETE" }),

  // Documents
  getDocuments: (params) => {
    const qs = new URLSearchParams();
    if (params?.collection_id) qs.set("collection_id", params.collection_id);
    if (params?.file_type) qs.set("file_type", params.file_type);
    if (params?.search) qs.set("search", params.search);
    if (params?.sort) qs.set("sort", params.sort);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiFetch(`/api/documents${suffix}`);
  },
  uploadDocument: (file, collectionId) => {
    const fd = new FormData();
    fd.append("file", file);
    if (collectionId) fd.append("collection_id", collectionId);
    return apiFetch("/api/documents/upload", { method: "POST", body: fd });
  },
  addUrlDocument: (url, collectionId) =>
    apiFetch("/api/documents/url", {
      method: "POST",
      body: JSON.stringify({ url, collection_id: collectionId || null }),
    }),
  uploadDocumentVersion: (documentId, file) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiFetch(`/api/documents/${documentId}/versions`, { method: "POST", body: fd });
  },
  patchDocument: (id, body) => apiFetch(`/api/documents/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  retryDocument: (id) => apiFetch(`/api/documents/${id}/retry`, { method: "POST" }),
  deleteDocument: (id) => apiFetch(`/api/documents/${id}`, { method: "DELETE" }),
  getDocumentChunks: (id, page) => apiFetch(`/api/documents/${id}/chunks${page ? `?page=${page}` : ""}`),
  openDocumentFile: async (id) => {
    const token = getToken();
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    const res = await fetch(apiUrl(`/api/documents/${id}/file`), { headers, credentials: "include" });
    if (!res.ok) {
      let detail = `Failed to open document (${res.status})`;
      try {
        const payload = await res.json();
        detail = typeof payload.detail === "string" ? payload.detail : detail;
      } catch {
        /* ignore */
      }
      throw new Error(detail);
    }
    const blob = await res.blob();
    const objectUrl = URL.createObjectURL(blob);
    const opened = window.open(objectUrl, "_blank", "noopener,noreferrer");
    if (!opened) {
      const a = document.createElement("a");
      a.href = objectUrl;
      a.download = `document-${id}`;
      a.click();
    }
    setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  },

  // Conversations & Chat
  getConversations: () => apiFetch("/api/conversations"),
  createConversation: (body) => apiFetch("/api/conversations", { method: "POST", body: JSON.stringify(body) }),
  getConversation: (id) => apiFetch(`/api/conversations/${id}`),
  renameConversation: (id, title) => apiFetch(`/api/conversations/${id}`, { method: "PATCH", body: JSON.stringify({ title }) }),
  deleteConversation: (id) => apiFetch(`/api/conversations/${id}`, { method: "DELETE" }),
  sendFeedback: (body) => apiFetch("/api/chat/feedback", { method: "POST", body: JSON.stringify(body) }),

  streamChat: async (payload, onEvent, signal) => {
    const token = getToken();
    const headers = { "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;

    const res = await fetch(apiUrl("/api/chat"), {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
      credentials: "include",
      signal,
    });
    if (!res.ok) {
      let msg = `Chat failed (${res.status})`;
      try {
        const err = await res.json();
        msg = err.detail || msg;
      } catch {
        /* ignore */
      }
      throw new Error(msg);
    }
    const reader = res.body?.getReader();
    if (!reader) throw new Error("Response stream unavailable.");
    const dec = new TextDecoder();
    let buf = "";

    const dispatch = (frame) => {
      const lines = frame.split(/\r?\n/);
      const ev = lines.find((l) => l.startsWith("event:"))?.slice(6).trim();
      const data = lines
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).trimStart())
        .join("\n");
      if (!ev || !data) return;
      onEvent(ev, JSON.parse(data));
    };

    for (;;) {
      const { value, done } = await reader.read();
      buf += done ? dec.decode() : dec.decode(value, { stream: true });
      const parts = buf.split(/\r?\n\r?\n/);
      buf = parts.pop() || "";
      for (const frame of parts) dispatch(frame);
      if (done) {
        if (buf.trim()) dispatch(buf);
        break;
      }
    }
  },

  // Search
  search: (body) => apiFetch("/api/search", { method: "POST", body: JSON.stringify(body) }),
  getSearchHistory: () => apiFetch("/api/search/history"),

  // Insights & Workflows
  getSummaries: (collectionId) => apiFetch(`/api/insights/summaries${collectionId ? `?collection_id=${collectionId}` : ""}`),
  getTopics: (collectionId) => apiFetch(`/api/insights/topics${collectionId ? `?collection_id=${collectionId}` : ""}`),
  getGraph: (collectionId) => apiFetch(`/api/insights/graph${collectionId ? `?collection_id=${collectionId}` : ""}`),
  compareDocuments: (documentIds, focus) =>
    apiFetch("/api/insights/compare", {
      method: "POST",
      body: JSON.stringify({ document_ids: documentIds, focus }),
    }),
  runWorkflow: (body) => apiFetch("/api/workflows/run", { method: "POST", body: JSON.stringify(body) }),

  // Study Assistant
  getFlashcards: (documentId) => apiFetch(`/api/study/flashcards${documentId ? `?document_id=${documentId}` : ""}`),
  generateFlashcards: (body) => apiFetch("/api/study/flashcards", { method: "POST", body: JSON.stringify(body) }),
  toggleFlashcardMastered: (id, mastered) =>
    apiFetch(`/api/study/flashcards/${id}`, { method: "PATCH", body: JSON.stringify({ mastered }) }),
  deleteFlashcard: (id) => apiFetch(`/api/study/flashcards/${id}`, { method: "DELETE" }),
  getQuizzes: () => apiFetch("/api/study/quiz"),
  generateQuiz: (body) => apiFetch("/api/study/quiz", { method: "POST", body: JSON.stringify(body) }),
  submitQuiz: (id, answers) => apiFetch(`/api/study/quiz/${id}/submit`, { method: "POST", body: JSON.stringify({ answers }) }),

  // Analytics, Evaluations, Settings & Health
  getHealth: () => apiFetch("/api/health"),
  getAnalytics: () => apiFetch("/api/analytics"),
  getModels: () => apiFetch("/api/models"),
  chooseModel: (model) => apiFetch("/api/settings/model", { method: "PATCH", body: JSON.stringify({ model }) }),
  getEvaluations: () => apiFetch("/api/evaluations"),
  runEvaluation: (body) => apiFetch("/api/evaluations/run", { method: "POST", body: JSON.stringify(body) }),
};
