"use client";

import { useState } from "react";
import { ShieldCheck, ShieldX } from "lucide-react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { PageHeader } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/feedback";
import { auditEventLabel } from "@/lib/audit-labels";
import { formatDate } from "@/lib/format";
import type { VerifyResult } from "@/lib/types";
import { ExportButton } from "@/features/exports/export-button";

const PAGE_SIZE = 50;

export default function AuditPage() {
  const toast = useToast();
  const [page, setPage] = useState(1);
  const [actor, setActor] = useState("");
  const [verify, setVerify] = useState<VerifyResult | null>(null);
  const { data, error, loading, reload } = useAsync(() => {
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (actor) p.set("actor", actor);
    return api.audit(p);
  }, [page, actor]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <>
      <PageHeader title="Audit trail" description="Append-only, SHA-256 hash-chained record of every system and human decision."
        actions={<div className="flex flex-wrap gap-2">
          <ExportButton path="/audit/export?format=json" filename="sentinels-audit-export.json" label="Export JSON (Verifiable)" />
          <ExportButton path="/audit/export?format=csv" filename="sentinels-audit-export.csv" label="Export CSV" />
          <button className="btn-primary" onClick={async () => {
          try { const r = await api.verifyAudit(); setVerify(r); reload(); }
          catch (e) { toast("error", e instanceof Error ? e.message : "Verification failed"); }
        }}><ShieldCheck className="h-4 w-4" aria-hidden="true" /> Verify chain integrity</button>
        </div>} />
      {verify && (
        <div role="status" className={`mb-4 flex items-center gap-2 rounded-md border p-3 text-sm ${verify.valid ? "border-success/50" : "border-danger/50"}`}>
          {verify.valid ? <ShieldCheck className="h-4 w-4 text-success" aria-hidden="true" /> : <ShieldX className="h-4 w-4 text-danger" aria-hidden="true" />}
          {verify.valid
            ? `Chain intact: ${verify.checked} entries verified${verify.hmac_checked ? " including HMAC signatures" : ""}.`
            : `Integrity failure at entry #${verify.first_invalid_id}: ${verify.reason}`}
        </div>
      )}
      <div className="mb-4">
        <label htmlFor="actor" className="mb-1 block text-xs font-medium text-muted-foreground">Filter by actor</label>
        <input id="actor" className="input w-56" placeholder="e.g. admin" value={actor} onChange={(e) => { setActor(e.target.value.trim()); setPage(1); }} />
      </div>
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <Skeleton className="h-64" />}
      {data && data.items.length === 0 && <EmptyState title="No audit entries" />}
      {data && data.items.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Audit entries, page {page} of {pages}</caption>
            <thead><tr><th scope="col">#</th><th scope="col">Time (UTC)</th><th scope="col">Event</th><th scope="col">Actor</th><th scope="col">Entity</th><th scope="col">Hash</th></tr></thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id}>
                  <td className="tabular-nums text-muted-foreground">{e.id}</td>
                  <td className="whitespace-nowrap">{formatDate(e.created_at)}</td>
                  <td className="font-medium">{auditEventLabel(e.event_type)}</td>
                  <td>{e.actor}<div className="text-xs text-muted-foreground">{e.actor_role}</div></td>
                  <td>{e.entity_type} #{e.entity_id}</td>
                  <td><code className="text-xs" title={e.hash}>{e.hash.slice(0, 12)}…</code></td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav aria-label="Pagination" className="flex items-center justify-between border-t border-border px-3 py-2 text-sm">
            <span className="text-muted-foreground">{data.total} entries · page {page} of {pages}</span>
            <div className="flex gap-2">
              <button className="btn-secondary" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
              <button className="btn-secondary" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</button>
            </div>
          </nav>
        </div>
      )}
    </>
  );
}
