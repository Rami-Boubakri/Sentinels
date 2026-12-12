import type { User } from "./types";

// Tokens live in sessionStorage (cleared with the tab) rather than localStorage.
// Trade-off documented in docs/threat-model.md (XSS mitigated by CSP + React escaping).
const KEY = "sentinels.session";

export interface Session {
  token: string;
  expiresAt: number;
  user: User;
}

export function loadSession(): Session | null {
  if (typeof window === "undefined") return null;
  const raw = window.sessionStorage.getItem(KEY);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw) as Session;
    return s.expiresAt > Date.now() ? s : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session): void {
  window.sessionStorage.setItem(KEY, JSON.stringify(s));
}

export function clearSession(): void {
  window.sessionStorage.removeItem(KEY);
}
