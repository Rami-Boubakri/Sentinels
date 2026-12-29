import { API_BASE, API_URL } from "./config";
import { clearSession, loadSession, notifySessionChange, saveSession, setSessionHint, type Session } from "./session";
import type { AdminUser, AdminUserCreate, AdminUserUpdate, AuditEntry, CustomerAnalytics, CustomerDossier, CustomerPage, EngineInfo,
  HealthInfo, Page, PayloadAnalysis, QuarantineItem, Report, ReportContent, TicketDetail, TicketSummary, User, VerifyResult } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown, public retryAfter?: number) {
    super(message);
  }
}

export interface TokenResponse {
  access_token: string;
  expires_in: number;
  refresh_expires_in?: number | null;
  user: User;
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => (d as { msg?: string }).msg ?? "Invalid input").join("; ");
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

async function toError(res: Response): Promise<ApiError> {
  let detail: unknown;
  try {
    detail = (await res.json()).detail;
  } catch {
    detail = undefined;
  }
  const retry = Number(res.headers.get("Retry-After"));
  return new ApiError(res.status, messageFrom(detail, `Request failed (${res.status})`), detail, Number.isFinite(retry) && retry > 0 ? retry : undefined);
}

function toSession(body: TokenResponse): Session {
  return { token: body.access_token, expiresAt: Date.now() + body.expires_in * 1000, user: body.user };
}

let refreshInFlight: Promise<Session | null> | null = null;

/**
 * Exchange the httpOnly refresh cookie for a new access token (refresh-token rotation).
 * Concurrent callers share one request so a rotated token is never replayed by this tab.
 */
export function refreshSession(): Promise<Session | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "include", cache: "no-store" });
        if (!res.ok) {
          await res.arrayBuffer().catch(() => undefined); // drain the body so the request completes
          if (res.status === 401) setSessionHint(false);
          return null;
        }
        const s = toSession((await res.json()) as TokenResponse);
        setSessionHint(true);
        saveSession(s);
        notifySessionChange(s);
        return s;
      } catch {
        return null;
      } finally {
        refreshInFlight = null;
      }
    })();
  }
  return refreshInFlight;
}

function expireSession(): void {
  clearSession();
  notifySessionChange(null);
  // Full reload on purpose: drops all in-memory state of the expired session.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign("/login?expired=1");
}

async function send(path: string, init: RequestInit, token: string | undefined): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof URLSearchParams)) headers.set("Content-Type", "application/json");
  return fetch(`${API_BASE}${path}`, { ...init, headers, credentials: "include", cache: "no-store" });
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const session = loadSession();
  let res = await send(path, init, session?.token);
  if (res.status === 401 && session && !path.startsWith("/auth/")) {
    // Access token expired or revoked: try one silent refresh, then replay the request once.
    const renewed = await refreshSession();
    if (renewed) res = await send(path, init, renewed.token);
    if (!renewed || res.status === 401) {
      expireSession();
    }
  }
  if (!res.ok) throw await toError(res);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

/** Fetch a protected file export with the bearer token (and one silent refresh on 401). */
export async function download(path: string, fallbackName: string): Promise<{ blob: Blob; name: string }> {
  const session = loadSession();
  let res = await send(path, { method: "GET" }, session?.token);
  if (res.status === 401 && session) {
    const renewed = await refreshSession();
    if (renewed) res = await send(path, { method: "GET" }, renewed.token);
    if (!renewed || res.status === 401) expireSession();
  }
  if (!res.ok) throw await toError(res);
  const disposition = res.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/.exec(disposition);
  return { blob: await res.blob(), name: match?.[1] ?? fallbackName };
}

export const api = {
  health: async (): Promise<HealthInfo> => {
    const res = await fetch(`${API_URL}/health`, { cache: "no-store" });
    if (!res.ok) throw new Error(`Health check failed (${res.status})`);
    return (await res.json()) as HealthInfo;
  },
  login: async (username: string, password: string): Promise<TokenResponse> => {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ username, password }),
      cache: "no-store",
    });
    if (!res.ok) throw await toError(res);
    return (await res.json()) as TokenResponse;
  },
  logout: async (allSessions = false): Promise<void> => {
    const session = loadSession();
    try {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          ...(session ? { Authorization: `Bearer ${session.token}` } : {}),
        },
        body: JSON.stringify({ all_sessions: allSessions }),
        cache: "no-store",
      }).then((res) => res.arrayBuffer());
    } catch {
      // Best effort: the local session is cleared regardless.
    }
  },
  tickets: (params: URLSearchParams) => request<Page<TicketSummary>>(`/tickets?${params}`),
  ticket: (id: string | number) => request<TicketDetail>(`/tickets/${id}`),
  submitEvent: (body: Record<string, unknown>) =>
    request<{ ticket_id: number; sanitization: string[]; security_score: number }>("/events", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  approve: (id: number, comment?: string) =>
    request("/reports/" + id + "/approve", { method: "POST", body: JSON.stringify({ comment }) }),
  reject: (id: number, reason: string) =>
    request("/reports/" + id + "/reject", { method: "POST", body: JSON.stringify({ reason }) }),
  retry: (id: number) => request("/reports/" + id + "/retry", { method: "POST" }),
  edit: (id: number, content: ReportContent) =>
    request<Report>("/reports/" + id, { method: "PATCH", body: JSON.stringify({ content }) }),
  customers: (params: URLSearchParams) => request<CustomerPage>(`/customers?${params}`),
  customerAnalytics: () => request<CustomerAnalytics>("/customers/analytics/summary"),
  customer: (id: string) => request<CustomerDossier>(`/customers/${encodeURIComponent(id)}`),
  unified: () => request<UnifiedStats>("/dashboards/unified"),
  department: (id: string) => request<DepartmentStats>(`/dashboards/department/${id}`),
  audit: (params: URLSearchParams) => request<Page<AuditEntry>>(`/audit?${params}`),
  verifyAudit: () => request<VerifyResult>("/audit/verify"),
  quarantine: () => request<QuarantineItem[]>("/security/quarantine"),
  release: (id: number) => request<{ ticket_id: number }>(`/security/quarantine/${id}/release`, { method: "POST" }),
  dismiss: (id: number) => request(`/security/quarantine/${id}/dismiss`, { method: "POST" }),
  analyzePayload: (payload: string, metadata?: Record<string, unknown>) =>
    request<PayloadAnalysis>("/security/analyze-payload", {
      method: "POST",
      body: JSON.stringify(metadata ? { payload, metadata } : { payload }),
    }),
  engineInfo: () => request<EngineInfo>("/security/engine-info"),
  users: () => request<AdminUser[]>("/users"),
  createUser: (body: AdminUserCreate) => request<AdminUser>("/users", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: number, body: AdminUserUpdate) =>
    request<AdminUser>("/users/" + id, { method: "PATCH", body: JSON.stringify(body) }),
};

export interface UnifiedStats {
  tickets: { total: number; open: number; by_status: Record<string, number> };
  reports: { total: number; pending_review: number; failed: number; by_status: Record<string, number> };
  risk_distribution: Record<string, number>;
  actions: Record<string, number>;
  departments: { id: string; name: string; by_status: Record<string, number> }[];
  watchlist: number;
  quarantine_open: number;
  sla?: { on_track: number; at_risk: number; breached: number; met: number };
}

export interface DepartmentStats {
  department: { id: string; name: string };
  reports: { total: number; pending_review: number; by_status: Record<string, number> };
  risk_distribution: Record<string, number>;
  actions: Record<string, number>;
  average_confidence: number | null;
}
