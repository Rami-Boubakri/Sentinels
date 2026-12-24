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
