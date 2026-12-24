// Thin fetch wrapper around the CodePilot AI FastAPI backend.
// Every request carries `Authorization: Bearer <key>`; the key lives in
// localStorage so it survives reloads and can be edited from Settings.

const API_BASE = "/api/v1";
export const API_KEY_STORAGE = "codepilot.apiKey";
export const DEFAULT_API_KEY = "dev-api-key";

function readStoredKey() {
  try {
    const stored = window.localStorage.getItem(API_KEY_STORAGE);
    if (stored && stored.trim()) return stored.trim();
  } catch {
    // localStorage can be unavailable (private mode, disabled storage).
  }
  return DEFAULT_API_KEY;
}

let apiKey = readStoredKey();

export function getApiKey() {
  return apiKey;
}

export function setApiKey(nextKey) {
  const normalized = (nextKey || "").trim() || DEFAULT_API_KEY;
  apiKey = normalized;
  try {
    window.localStorage.setItem(API_KEY_STORAGE, apiKey);
  } catch {
    // Ignore storage failures; the key still applies for this session.
  }
  return apiKey;
}

export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function errorMessage(error) {
  if (!error) return "Unknown error";
  if (typeof error === "string") return error;
  if (error instanceof Error && error.message) return error.message;
  return "Unexpected error";
}

async function readBody(response) {
  let text;
  try {
    text = await response.text();
  } catch {
    return null;
  }
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function extractDetail(data, fallback) {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = data.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI validation errors: [{loc, msg, type}, ...]
      const parts = detail
        .map((item) => {
          if (item && typeof item === "object" && item.msg) {
            const loc = Array.isArray(item.loc) ? item.loc.join(".") : "";
            return loc ? `${loc}: ${item.msg}` : String(item.msg);
          }
          return typeof item === "string" ? item : JSON.stringify(item);
        })
        .filter(Boolean);
      if (parts.length > 0) return parts.join("; ");
    } else if (detail != null) {
      return JSON.stringify(detail);
    }
  }
  if (typeof data === "string" && data.trim()) return data.trim().slice(0, 300);
  return fallback;
}

async function request(path, { method = "GET", body, headers = {}, signal } = {}) {
  const requestHeaders = { Authorization: `Bearer ${apiKey}`, ...headers };
  let payload;
  if (body !== undefined) {
    requestHeaders["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: requestHeaders,
      body: payload,
      signal,
    });
  } catch (error) {
    if (error && error.name === "AbortError") throw error;
    const reason = error instanceof Error ? error.message : "network error";
    throw new ApiError(
      `Cannot reach the CodePilot API at ${API_BASE} (${reason}). Check that the backend is running and reachable.`,
      0,
      null,
    );
  }

  const data = await readBody(response);
  if (!response.ok) {
    const message = extractDetail(data, `Request failed with status ${response.status}`);
    throw new ApiError(message, response.status, data);
  }
  return data;
}

export function makeIdempotencyKey() {
  try {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
  } catch {
    // Fall through to the manual key below.
  }
  const random = Math.random().toString(36).slice(2, 12);
  return `run-${Date.now().toString(36)}-${random}`;
}

export const api = {
  listProjects: () => request("/projects"),
  createProject: (payload) => request("/projects", { method: "POST", body: payload }),

  listRuns: (limit = 50) => request(`/runs?limit=${encodeURIComponent(limit)}`),
  createRun: (payload) =>
    request("/runs", {
      method: "POST",
      body: payload,
      headers: { "Idempotency-Key": makeIdempotencyKey() },
    }),
  getRun: (runId) => request(`/runs/${encodeURIComponent(runId)}`),
  updateRun: (runId, payload) =>
    request(`/runs/${encodeURIComponent(runId)}`, { method: "PATCH", body: payload }),

  sandboxExecute: (runId, payload) =>
    request(`/runs/${encodeURIComponent(runId)}/sandbox-execute`, {
      method: "POST",
      body: payload,
    }),

  analyze: (runId) =>
    request(`/runs/${encodeURIComponent(runId)}/analyze`, { method: "POST" }),
  proposePatch: (runId) =>
    request(`/runs/${encodeURIComponent(runId)}/propose-patch`, { method: "POST" }),
  generateTests: (runId) =>
    request(`/runs/${encodeURIComponent(runId)}/generate-tests`, { method: "POST" }),
  review: (runId, payload = {}) =>
    request(`/runs/${encodeURIComponent(runId)}/review`, { method: "POST", body: payload }),
  verify: (runId, payload = {}) =>
    request(`/runs/${encodeURIComponent(runId)}/verify`, { method: "POST", body: payload }),
  securityScan: (runId, payload = {}) =>
    request(`/runs/${encodeURIComponent(runId)}/security-scan`, {
      method: "POST",
      body: payload,
    }),
  // One-click bounded auto-repair: propose patch -> verify -> retry up to max_attempts.
  solve: (runId, payload = { max_attempts: 2 }) =>
    request(`/runs/${encodeURIComponent(runId)}/solve`, { method: "POST", body: payload }),

  listEvents: (runId) => request(`/runs/${encodeURIComponent(runId)}/events`),
  listArtifacts: (runId) => request(`/runs/${encodeURIComponent(runId)}/artifacts`),

  getModelsStatus: () => request("/models/status"),
  getAiPolicy: () => request("/orgs/me/ai-policy"),
  updateAiPolicy: (payload) =>
    request("/orgs/me/ai-policy", { method: "PATCH", body: payload }),
  listModelCalls: (limit = 25) => request(`/models/calls?limit=${encodeURIComponent(limit)}`),
};
