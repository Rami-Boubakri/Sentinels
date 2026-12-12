"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { IDLE_TIMEOUT_MS } from "@/lib/config";
import { clearSession, loadSession, saveSession, type Session } from "@/lib/session";
import type { Role } from "@/lib/types";

interface AuthCtx {
  session: Session | null;
  ready: boolean;
  login: (u: string, p: string) => Promise<void>;
  logout: (reason?: string) => void;
  hasRole: (...roles: Role[]) => boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    // Hydrate from sessionStorage after mount (not available during SSR).
    const s = loadSession();
    queueMicrotask(() => {
      setSession(s);
      setReady(true);
    });
  }, []);

  const logout = useCallback((reason?: string) => {
    clearSession();
    setSession(null);
    router.replace(reason ? `/login?${reason}=1` : "/login");
  }, [router]);

  const login = useCallback(async (username: string, password: string) => {
    const res = await api.login(username, password);
    const s = { token: res.access_token, expiresAt: Date.now() + res.expires_in * 1000, user: res.user };
    saveSession(s);
    setSession(s);
  }, []);

  // Idle timeout + hard token expiry.
  useEffect(() => {
    if (!session) return;
    let idle = setTimeout(() => logout("idle"), IDLE_TIMEOUT_MS);
    const reset = () => { clearTimeout(idle); idle = setTimeout(() => logout("idle"), IDLE_TIMEOUT_MS); };
    const events = ["mousedown", "keydown", "scroll", "touchstart"] as const;
    events.forEach((e) => window.addEventListener(e, reset, { passive: true }));
    const hard = setTimeout(() => logout("expired"), Math.max(0, session.expiresAt - Date.now()));
    return () => { clearTimeout(idle); clearTimeout(hard); events.forEach((e) => window.removeEventListener(e, reset)); };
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
