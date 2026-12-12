"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn("animate-pulse rounded-md bg-muted motion-reduce:animate-none", className)} />;
}

export function EmptyState({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-border p-10 text-center">
      <p className="font-semibold">{title}</p>
      {children && <div className="mt-1 text-sm text-muted-foreground">{children}</div>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-danger/40 bg-danger/8 p-4 text-sm">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
      <div className="flex-1">
        <p className="font-semibold text-danger">Something went wrong</p>
        <p className="text-foreground">{message}</p>
      </div>
      {onRetry && (
        <button onClick={onRetry} className="btn-secondary">
          Retry
        </button>
      )}
    </div>
  );
}

type Toast = { id: number; tone: "success" | "error" | "info"; text: string };
const ToastCtx = createContext<(tone: Toast["tone"], text: string) => void>(() => undefined);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((tone: Toast["tone"], text: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, tone, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 6000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div aria-live="polite" role="status" className="fixed bottom-4 right-4 z-50 flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2">
        {toasts.map((t) => {
          const Icon = t.tone === "success" ? CheckCircle2 : t.tone === "error" ? AlertTriangle : Info;
          return (
            <div key={t.id} className={cn("flex items-start gap-2 rounded-lg border bg-card p-3 text-sm shadow-lg",
              t.tone === "error" ? "border-danger/50" : t.tone === "success" ? "border-success/50" : "border-border")}>
              <Icon aria-hidden="true" className={cn("mt-0.5 h-4 w-4 shrink-0", t.tone === "error" ? "text-danger" : t.tone === "success" ? "text-success" : "text-info")} />
              <span className="flex-1">{t.text}</span>
              <button aria-label="Dismiss notification" onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))}>
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

export function ConfirmDialog({
  open, title, description, confirmLabel, tone = "primary", requireReason = false, onConfirm, onCancel,
}: {
  open: boolean; title: string; description: string; confirmLabel: string; tone?: "primary" | "danger";
  requireReason?: boolean; onConfirm: (reason: string) => void; onCancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [reason, setReason] = useState("");
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  const disabled = requireReason && reason.trim().length < 3;
  return (
    <dialog ref={ref} onCancel={onCancel} aria-labelledby="confirm-title" aria-describedby="confirm-desc"
      className="m-auto w-[28rem] max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-card p-0 text-foreground shadow-2xl backdrop:bg-black/50">
      <form method="dialog" className="space-y-4 p-6" onSubmit={(e) => { e.preventDefault(); if (!disabled) { onConfirm(reason); setReason(""); } }}>
        <h2 id="confirm-title" className="text-lg font-semibold">{title}</h2>
        <p id="confirm-desc" className="text-sm text-muted-foreground">{description}</p>
        {requireReason && (
          <div className="space-y-1">
            <label htmlFor="confirm-reason" className="text-sm font-medium">Reason (required)</label>
            <textarea id="confirm-reason" value={reason} onChange={(e) => setReason(e.target.value)} className="input h-24" required minLength={3} maxLength={500} />
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => { setReason(""); onCancel(); }}>Cancel</button>
          <button type="submit" disabled={disabled} className={tone === "danger" ? "btn-danger" : "btn-primary"}>{confirmLabel}</button>
        </div>
      </form>
    </dialog>
  );
}
