"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Loader2, Send } from "lucide-react";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/features/auth/auth-provider";
import { PageHeader } from "@/components/ui/stat";
import { useToast } from "@/components/ui/feedback";
import { EVENT_TYPES } from "@/lib/format";

const CUSTOMERS = [
  ["CUST-XYZ-001", "XYZ Industries SA"], ["CUST-ABC-002", "ABC Textiles SARL"], ["CUST-SAM-003", "Samir Logistics Group"],
  ["CUST-BAC-004", "Ben Ali Construction SA"], ["CUST-MED-005", "MedTech Innov SUARL"], ["CUST-GFE-006", "Green Future Energy SA"],
  ["CUST-OPT-007", "Optima Retail Group"],
];
const MAX = 8000;

export default function SubmitPage() {
  const router = useRouter();
  const toast = useToast();
  const { hasRole } = useAuth();
  const [form, setForm] = useState({ customer_id: "CUST-XYZ-001", event_type: "early_warning", details: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!hasRole("admin", "operator")) return <p role="alert">You do not have permission to submit events.</p>;

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="Submit event" description="Inputs are validated, scanned for prompt injection and sanitised before any agent sees them." />
      <form className="card space-y-5 p-6" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
          const res = await api.submitEvent({ source: "dashboard", ...form });
          toast("success", "Event accepted. Agents are analysing it.");
          router.push(`/tickets/${res.ticket_id}`);
        } catch (err) {
          const msg = err instanceof ApiError && err.status === 403 ? `${err.message}. A security analyst will review it.` : err instanceof Error ? err.message : "Submission failed";
          setError(msg);
          setBusy(false);
        }
      }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor="customer" className="text-sm font-medium">Customer</label>
            <select id="customer" className="input" value={form.customer_id} onChange={(e) => setForm({ ...form, customer_id: e.target.value })}>
              {CUSTOMERS.map(([v, l]) => <option key={v} value={v}>{l} ({v})</option>)}
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor="etype" className="text-sm font-medium">Event type</label>
            <select id="etype" className="input" value={form.event_type} onChange={(e) => setForm({ ...form, event_type: e.target.value })}>
              {Object.entries(EVENT_TYPES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>
        </div>
        <div className="space-y-1">
          <div className="flex justify-between">
            <label htmlFor="details" className="text-sm font-medium">Event details</label>
            <span id="details-count" className="text-xs tabular-nums text-muted-foreground">{form.details.length}/{MAX}</span>
          </div>
          <textarea id="details" aria-describedby="details-help details-count" className="input h-52 leading-relaxed" minLength={20} maxLength={MAX} required
            value={form.details} onChange={(e) => setForm({ ...form, details: e.target.value })}
            placeholder="e.g. 2 missed installments at 45 DPD, turnover down 35% over 6 months, late filing of audited statements…" />
          <p id="details-help" className="text-xs text-muted-foreground">Minimum 20 characters. Do not paste personal identifiers beyond what the case requires.</p>
        </div>
        {error && <p role="alert" className="rounded-md border border-danger/40 bg-danger/8 p-3 text-sm text-danger">{error}</p>}
        <button type="submit" className="btn-primary w-full" disabled={busy}>
          {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Send className="h-4 w-4" aria-hidden="true" />} Launch pipeline
        </button>
      </form>
    </div>
  );
}
