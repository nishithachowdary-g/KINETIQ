import type {
  AuthResponse,
  ComparisonResponse,
  HealthResponse,
  HttpMethod,
  TestProfile,
  TestRunDetail,
  TestRunSummary,
  User,
} from "../types/kinetiq";

const RAW_API_BASE = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/+$/, "");
const API_BASE = RAW_API_BASE;
const WS_BASE = (
  import.meta.env.VITE_WS_BASE_URL ||
  (RAW_API_BASE
    ? RAW_API_BASE.replace(/^https:\/\//i, "wss://").replace(/^http:\/\//i, "ws://")
    : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`)
)
  .trim()
  .replace(/\/+$/, "");

const TOKEN_STORAGE_KEY = "kinetiq_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore JSON parse error
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),

  register: (payload: { email: string; full_name: string; password: string }) =>
    request<AuthResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  me: () => request<User>("/api/auth/me"),

  listTests: () => request<TestRunSummary[]>("/api/tests"),

  getTest: (id: number) => request<TestRunDetail>(`/api/tests/${id}`),

  createTest: (payload: {
    name: string;
    target_url: string;
    method: HttpMethod;
    headers?: Record<string, string>;
    request_body?: unknown;
    test_type: TestProfile;
    virtual_users: number;
    duration_seconds: number;
  }) =>
    request<TestRunDetail>("/api/tests", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  stopTest: (id: number) =>
    request<{ test_id: number; stop_requested: boolean; status: string }>(`/api/tests/${id}/stop`, {
      method: "POST",
    }),

  deleteTest: (id: number) =>
    request<void>(`/api/tests/${id}`, {
      method: "DELETE",
    }),

  compareTests: (ids: number[]) =>
    request<ComparisonResponse>(`/api/tests/compare?ids=${ids.join(",")}`),

  downloadReport: async (id: number, format: "json" | "markdown" | "csv") => {
    const token = getStoredToken();
    const response = await fetch(`${API_BASE}/api/tests/${id}/report?format=${format}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) {
      throw new Error(`Failed to export ${format} report`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const ext = format === "markdown" ? "md" : format;
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `kinetiq-report-${id}.${ext}`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  },

  getWebSocketUrl: (testId: number) => `${WS_BASE}/ws/tests/${testId}`,
};
