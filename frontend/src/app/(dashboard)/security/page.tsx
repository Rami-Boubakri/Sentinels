"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { PageHeader } from "@/components/ui/stat";
import { ConfirmDialog, EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/feedback";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { formatDate } from "@/lib/format";
import type { QuarantineItem } from "@/lib/types";

export default function SecurityPage() {
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api.quarantine(), []);
  const [pending, setPending] = useState<{ kind: "release" | "dismiss"; item: QuarantineItem } | null>(null);
  return (
    <>
      <PageHeader title="Security quarantine" description="Submissions blocked by the prompt-injection defence, awaiting analyst triage." />
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <Skeleton className="h-64" />}
      {data && data.length === 0 && <EmptyState title="Nothing in quarantine">No blocked submissions.</EmptyState>}
      {data && data.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Quarantined submissions</caption>
            <thead><tr><th scope="col">#</th><th scope="col">Received</th><th scope="col">Submitted by</th><th scope="col">Score</th><th scope="col">Detected techniques</th><th scope="col">Excerpt</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {data.map((q) => (
                <tr key={q.id}>
                  <td className="tabular-nums">{q.id}</td>
                  <td className="whitespace-nowrap">{formatDate(q.created_at)}</td>
                  <td>{q.submitted_by}</td>
                  <td className="tabular-nums">{q.score.toFixed(2)}</td>
                  <td><ul className="flex flex-wrap gap-1">{[...new Set(q.findings.map((f) => f.tier_name))].map((t) => <li key={t}><Badge tone="danger">{t.replace(/_/g, " ")}</Badge></li>)}</ul></td>
                  <td className="max-w-xs"><p className="line-clamp-2 text-xs text-muted-foreground">{q.payload.details}</p></td>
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
            if (kind === "release") { const r = await api.release(item.id); toast("success", `Released as ticket #${r.ticket_id}`); }
            else { await api.dismiss(item.id); toast("success", "Submission dismissed"); }
          } catch (e) { toast("error", e instanceof Error ? e.message : "Action failed"); }
          reload();
        }} />
    </>
  );
}
