"use client";

import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { PageHeader } from "@/components/ui/stat";
import { ConfirmDialog, EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/feedback";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { formatDate } from "@/lib/format";
import { PayloadLab } from "@/features/security/payload-lab";
import type { QuarantineItem } from "@/lib/types";

type Tab = "quarantine" | "lab";
const TABS: { id: Tab; label: string }[] = [
  { id: "quarantine", label: "Quarantine triage" },
  { id: "lab", label: "Payload Lab" },
];

function QuarantineTriage() {
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api.quarantine(), []);
  const [pending, setPending] = useState<{ kind: "release" | "dismiss"; item: QuarantineItem } | null>(null);
  return (
    <>
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <Skeleton className="h-64" />}
      {data && data.length === 0 && <EmptyState title="Nothing in quarantine">No blocked submissions.</EmptyState>}
      {data && data.length > 0 && (
        <div className="card overflow-x-auto" role="region" aria-label="Quarantined submissions" tabIndex={0}>
          <table className="table-base">
            <caption className="sr-only">Quarantined submissions</caption>
            <thead><tr><th scope="col">#</th><th scope="col">Received</th><th scope="col">Submitted by</th><th scope="col">Score</th><th scope="col">Detected techniques</th><th scope="col">Excerpt</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {data.map((q) => (
                <tr key={q.id}>
                  <td className="tabular-nums">{q.id}</td>
                  <td className="whitespace-nowrap">{formatDate(q.created_at)}</td>
                  <td>{q.submitted_by}</td>
                  <td className="tabular-nums">{typeof q.score === "number" ? q.score.toFixed(2) : "—"}</td>
                  <td><ul className="flex flex-wrap gap-1">{[...new Set((q.findings ?? []).map((f) => {
                    const name = typeof f?.tier_name === "string" && f.tier_name.trim()
                      ? f.tier_name
                      : typeof (f as unknown as { tier?: unknown })?.tier === "string"
                        ? String((f as unknown as { tier?: unknown }).tier)
                        : "";
                    return name.trim();
                  }).filter(Boolean))].map((t) => <li key={t}><Badge tone="danger">{t.replace(/_/g, " ")}</Badge></li>)}</ul></td>
                  <td className="max-w-xs"><p className="line-clamp-2 text-xs text-muted-foreground">{q.payload?.details ?? "—"}</p></td>
                  <td><StatusBadge status={q.status} /></td>
                  <td className="whitespace-nowrap">
                    {q.status === "quarantined" && (
                      <div className="flex gap-2">
                        <button className="btn-secondary" onClick={() => setPending({ kind: "release", item: q })}>Release</button>
                        <button className="btn-danger" onClick={() => setPending({ kind: "dismiss", item: q })}>Dismiss</button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <ConfirmDialog open={!!pending}
        title={pending?.kind === "release" ? "Release as false positive?" : "Dismiss this submission?"}
        description={pending?.kind === "release" ? "The event will be sanitised and sent to the orchestrator. Only release inputs you have reviewed." : "The submission stays recorded but will never reach an agent."}
        confirmLabel={pending?.kind === "release" ? "Release" : "Dismiss"} tone={pending?.kind === "dismiss" ? "danger" : "primary"}
        onCancel={() => setPending(null)}
        onConfirm={async () => {
          if (!pending) return;
          const { kind, item } = pending;
          setPending(null);
          try {
            if (kind === "release") { const r = await api.release(item.id); toast("success", "Released as ticket #" + r.ticket_id); }
            else { await api.dismiss(item.id); toast("success", "Submission dismissed"); }
          } catch (e) { toast("error", e instanceof Error ? e.message : "Action failed"); }
          reload();
        }} />
    </>
  );
}

export default function SecurityPage() {
  const [tab, setTab] = useState<Tab>("quarantine");
  const refs = useRef<Record<Tab, HTMLButtonElement | null>>({ quarantine: null, lab: null });

  function onKeyDown(e: React.KeyboardEvent<HTMLButtonElement>) {
    const idx = TABS.findIndex((t) => t.id === tab);
    let next: number | null = null;
    if (e.key === "ArrowRight") next = (idx + 1) % TABS.length;
    if (e.key === "ArrowLeft") next = (idx - 1 + TABS.length) % TABS.length;
    if (e.key === "Home") next = 0;
    if (e.key === "End") next = TABS.length - 1;
    if (next === null) return;
    e.preventDefault();
    const id = TABS[next].id;
    setTab(id);
    refs.current[id]?.focus();
  }

  return (
    <>
      <PageHeader title="Security" description="Triage submissions blocked by the prompt-injection defence and test payloads against the three-layer engine." />
      <div role="tablist" aria-label="Security sections" className="mb-4 flex gap-1 overflow-x-auto border-b border-border">
        {TABS.map((t) => (
          <button key={t.id} ref={(el) => { refs.current[t.id] = el; }} type="button" role="tab" id={"tab-" + t.id}
            aria-selected={tab === t.id} aria-controls={"panel-" + t.id} tabIndex={tab === t.id ? 0 : -1}
            onClick={() => setTab(t.id)} onKeyDown={onKeyDown}
            className={"-mb-px whitespace-nowrap border-b-2 px-4 py-2 text-sm font-medium " + (tab === t.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground")}>
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="panel-quarantine" aria-labelledby="tab-quarantine" hidden={tab !== "quarantine"} tabIndex={0}>
        {tab === "quarantine" && <QuarantineTriage />}
      </div>
      <div role="tabpanel" id="panel-lab" aria-labelledby="tab-lab" hidden={tab !== "lab"} tabIndex={0}>
        {tab === "lab" && <PayloadLab />}
      </div>
    </>
  );
}
