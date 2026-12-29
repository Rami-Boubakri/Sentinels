import type { User } from "./types";

// The short-lived access token lives in sessionStorage (cleared with the tab). The refresh token is
// never readable by scripts: the API keeps it in an httpOnly, SameSite=Lax cookie scoped to
// /api/v1/auth. See docs/decisions/0006-refresh-token-rotation.md.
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
    return JSON.parse(raw) as Session;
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

type Listener = (s: Session | null) => void;
const listeners = new Set<Listener>();

/** Subscribe to session changes made outside React (e.g. a silent token refresh). */
export function onSessionChange(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function notifySessionChange(s: Session | null): void {
  listeners.forEach((l) => l(s));
}

// Non-sensitive hint (no token) that a refresh cookie may exist. It lets the console skip the
// refresh request for visitors who never signed in, so anonymous visits to /login produce no
// failed request and no browser console error. The httpOnly cookie itself stays unreadable.
const HINT_KEY = "sentinels.session-hint";

export function hasSessionHint(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(HINT_KEY) === "1";
  } catch {
    return false;
  }
}

export function setSessionHint(present: boolean): void {
  try {
    if (present) window.localStorage.setItem(HINT_KEY, "1");
    else window.localStorage.removeItem(HINT_KEY);
  } catch {
    // Storage unavailable (private mode restrictions): fall back to attempting a refresh.
  }
}

/** Landing route for each role after sign-in or when visiting / or /dashboard. */
export function defaultHomeForUser(user: User): string {
  if (user.role === "department_worker") {
    return user.department_id ? `/departments/${user.department_id}` : "/tickets";
  }
  return "/dashboard";
}
