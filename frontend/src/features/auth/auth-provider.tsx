"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api, refreshSession } from "@/lib/api";
import { IDLE_TIMEOUT_MS } from "@/lib/config";
import { clearSession, hasSessionHint, loadSession, notifySessionChange, onSessionChange, saveSession, setSessionHint, type Session } from "@/lib/session";
import type { Role } from "@/lib/types";

interface AuthCtx {
  session: Session | null;
  ready: boolean;
  login: (u: string, p: string) => Promise<Session>;
  logout: (reason?: string) => void;
  hasRole: (...roles: Role[]) => boolean;
}

const Ctx = createContext<AuthCtx | null>(null);
/** Refresh the access token this long before it expires while the user is active. */
const REFRESH_LEEWAY_MS = 60_000;

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => onSessionChange(setSession), []);

  useEffect(() => {
    // Hydrate from sessionStorage after mount (not available during SSR); if the access token is
    // missing or expired, try the httpOnly refresh cookie before treating the user as signed out.
    const s = loadSession();
    if (s && s.expiresAt > Date.now()) {
      queueMicrotask(() => {
        setSession(s);
        setReady(true);
      });
      return;
    }
    if (!s && !hasSessionHint()) {
      // Never signed in on this browser (or signed out): there is no refresh cookie to exchange,
      // so skip the request instead of provoking a 401.
      queueMicrotask(() => setReady(true));
      return;
    }
    let cancelled = false;
    refreshSession().then((renewed) => {
      if (cancelled) return;
      if (!renewed) clearSession();
      setSession(renewed);
      setReady(true);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const logout = useCallback((reason?: string) => {
    void api.logout();
    setSessionHint(false);
    clearSession();
    notifySessionChange(null);
    setSession(null);
    router.replace(reason ? `/login?${reason}=1` : "/login");
  }, [router]);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api.login(username, password);
    const s = { token: res.access_token, expiresAt: Date.now() + res.expires_in * 1000, user: res.user };
    setSessionHint(true);
    saveSession(s);
    setSession(s);
    return s;
  }, []);

  // Idle timeout + proactive refresh before the access token expires.
  useEffect(() => {
    if (!session) return;
    let idle = setTimeout(() => logout("idle"), IDLE_TIMEOUT_MS);
    const reset = () => { clearTimeout(idle); idle = setTimeout(() => logout("idle"), IDLE_TIMEOUT_MS); };
    const events = ["mousedown", "keydown", "scroll", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, reset, { passive: true }));
    const delay = Math.max(0, session.expiresAt - Date.now() - REFRESH_LEEWAY_MS);
    const refreshTimer = setTimeout(() => {
      refreshSession().then((renewed) => {
        if (!renewed) logout("expired");
      });
    }, delay);
    return () => { clearTimeout(idle); clearTimeout(refreshTimer); events.forEach((e) => window.removeEventListener(e, reset)); };
  }, [session, logout]);

  const value = useMemo<AuthCtx>(() => ({
    session, ready, login, logout,
    hasRole: (...roles) => !!session && roles.includes(session.user.role),
  }), [session, ready, login, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
