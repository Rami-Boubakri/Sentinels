import { API_BASE } from "./config";
import { clearSession, loadSession } from "./session";
import type { AuditEntry, Page, QuarantineItem, Report, ReportContent, TicketDetail, TicketSummary, User, VerifyResult } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public detail?: unknown) {
    super(message);
  }
}

function messageFrom(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => (d as { msg?: string }).msg ?? "Invalid input").join("; ");
  if (detail && typeof detail === "object" && "message" in detail) return String((detail as { message: unknown }).message);
  return fallback;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const session = loadSession();
  const headers = new Headers(init.headers);
  if (session) headers.set("Authorization", `Bearer ${session.token}`);
  if (init.body && !(init.body instanceof URLSearchParams)) headers.set("Content-Type", "application/json");
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  if (res.status === 401 && session) {
    clearSession();
    // Full reload on purpose: drops all in-memory state of the expired session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login?expired=1");
  }
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json()).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(res.status, messageFrom(detail, `Request failed (${res.status})`), detail);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export const api = {
  login: (username: string, password: string) =>
    request<{ access_token: string; expires_in: number; user: User }>("/auth/token", {
      method: "POST",
      body: new URLSearchParams({ username, password }),
    }),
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
  unified: () => request<UnifiedStats>("/dashboards/unified"),
  department: (id: string) => request<DepartmentStats>(`/dashboards/department/${id}`),
  audit: (params: URLSearchParams) => request<Page<AuditEntry>>(`/audit?${params}`),
  verifyAudit: () => request<VerifyResult>("/audit/verify"),
  quarantine: () => request<QuarantineItem[]>("/security/quarantine"),
  release: (id: number) => request<{ ticket_id: number }>(`/security/quarantine/${id}/release`, { method: "POST" }),
  dismiss: (id: number) => request(`/security/quarantine/${id}/dismiss`, { method: "POST" }),
};

export interface UnifiedStats {
  tickets: { total: number; open: number; by_status: Record<string, number> };
  reports: { total: number; pending_review: number; failed: number; by_status: Record<string, number> };
  risk_distribution: Record<string, number>;
  actions: Record<string, number>;
  departments: { id: string; name: string; by_status: Record<string, number> }[];
  watchlist: number;
  quarantine_open: number;
}

export interface DepartmentStats {
  department: { id: string; name: string };
  reports: { total: number; pending_review: number; by_status: Record<string, number> };
  risk_distribution: Record<string, number>;
  actions: Record<string, number>;
  average_confidence: number | null;
}
