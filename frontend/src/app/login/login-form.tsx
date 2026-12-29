"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck, Loader2 } from "lucide-react";
import { useAuth } from "@/features/auth/auth-provider";
import { ApiError } from "@/lib/api";
import { defaultHomeForUser } from "@/lib/session";

export function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Read the optional notice from the query string after mount so the form itself is part of the
  // server-rendered HTML and paints immediately (no Suspense fallback before hydration).
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const text = params.has("idle")
      ? "You were signed out after 15 minutes of inactivity."
      : params.has("expired")
        ? "Your session expired. Please sign in again."
        : null;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (text) setNotice(text);
  }, []);

  return (
    <form
      className="card w-full max-w-sm space-y-4 p-6 shadow-sm"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const session = await login(username, password);
          router.replace(defaultHomeForUser(session.user));
        } catch (err) {
          if (err instanceof ApiError && err.status === 423) {
            const minutes = err.retryAfter ? Math.max(1, Math.ceil(err.retryAfter / 60)) : null;
            setError(
              "Your account is temporarily locked after too many failed sign-in attempts." +
                (minutes ? ` Try again in about ${minutes} minute${minutes > 1 ? "s" : ""}.` : " Please try again later.") +
                " Contact your administrator if you need access sooner.",
            );
          } else if (err instanceof ApiError && err.status === 429) {
            setError("Too many sign-in attempts from this location. Please wait a minute and try again.");
          } else {
            setError(err instanceof Error ? err.message : "Sign-in failed");
          }
          setBusy(false);
        }
      }}
    >
      <div className="flex items-center gap-2">
        <ShieldCheck className="h-6 w-6 text-primary" aria-hidden="true" />
        <h1 className="text-xl font-semibold">Sentinels Console</h1>
      </div>
      <p className="text-sm text-muted-foreground">Sign in with your bank credentials. Access is logged.</p>
      {notice && <p role="status" className="rounded-md border border-border bg-muted p-2 text-sm">{notice}</p>}
      {error && <p role="alert" className="rounded-md border border-danger/40 bg-danger/8 p-2 text-sm text-danger">{error}</p>}
      <div className="space-y-1">
        <label htmlFor="username" className="text-sm font-medium">Username</label>
        <input id="username" name="username" className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required />
      </div>
      <div className="space-y-1">
        <label htmlFor="password" className="text-sm font-medium">Password</label>
        <input id="password" name="password" type="password" className="input" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
      </div>
      <button type="submit" className="btn-primary w-full" disabled={busy}>
        {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />} Sign in
      </button>
    </form>
  );
}
