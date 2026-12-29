"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowLeft, Cpu } from "lucide-react";
import { api } from "@/lib/api";
import { subscribe } from "@/lib/sse";
import { useAsync } from "@/features/use-async";
import { useAuth } from "@/features/auth/auth-provider";
import { ConfirmDialog, ErrorState, Skeleton, useToast } from "@/components/ui/feedback";
import { Badge, RiskBadge, SlaBadge, StatusBadge } from "@/components/ui/badge";
import { DEPARTMENTS, EVENT_TYPES, formatDate, formatTnd, humanize, percent, ticketRef } from "@/lib/format";
import type { HealthInfo, Report, ReportContent } from "@/lib/types";
import { ExportButton } from "@/features/exports/export-button";
import { ACTION_PARAMETERS, EditReportDialog, PARAMETER_LABELS, type ParameterKey } from "@/features/reports/edit-report-dialog";
import { actionSummary, reviewerLabel } from "@/lib/audit-labels";

/** Parameters that belong to the action type and carry a value, in the order used by the Modify dialog. */
function relevantParameters(actionType: string | undefined, parameters: ReportContent["parameters"]): [ParameterKey, number][] {
  const fields = ACTION_PARAMETERS[actionType ?? ""] ?? [];
  return fields.flatMap((f) => {
    const v = parameters?.[f.key];
    return v == null ? [] : [[f.key, v] as [ParameterKey, number]];
  });
}

type Pending = { kind: "approve" | "reject" | "retry" | "edit"; report: Report } | null;

function formatProvider(provider: string, activeModel?: string): string {
  if (provider === "groq") return activeModel && activeModel !== "mock" ? `Groq · ${activeModel}` : "Groq";
  if (provider === "mock") return "Mock (offline)";
  return provider;
}

function ReportCard({ report, canAct, activeModel, onAction }: { report: Report; canAct: boolean; activeModel?: string; onAction: (p: NonNullable<Pending>) => void }) {
  const c = report.content ?? {};
  const action = (report.actions ?? [])[0];
  return (
    <article className="card p-4" aria-labelledby={`r${report.id}`}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-primary" aria-hidden="true" />
          <h3 id={`r${report.id}`} className="font-semibold">{DEPARTMENTS[report.department_id] ?? report.department_id}</h3>
          {report.human_edited && <Badge tone="info">Human edited</Badge>}
          <span className="text-xs text-muted-foreground">v{report.version} · {formatProvider(report.llm_provider, activeModel)}</span>
        </div>
        <div className="flex items-center gap-2"><RiskBadge level={report.risk_level} /><StatusBadge status={report.status} /></div>
      </header>
      {report.llm_error ? (
        <p role="alert" className="mt-3 rounded-md border border-danger/40 bg-danger/8 p-3 text-sm">
          <span className="font-semibold text-danger">Analysis failed.</span> {report.llm_error}
        </p>
      ) : report.status === "reanalyzing" ? (
        <div className="mt-3 space-y-2" aria-busy="true"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-1/2" /></div>
      ) : (
        <dl className="mt-3 grid gap-3 text-sm md:grid-cols-[10rem_1fr]">
          <dt className="font-medium text-muted-foreground">Analysis</dt><dd>{c.analysis}</dd>
          <dt className="font-medium text-muted-foreground">Proposed action</dt>
          <dd><span className="font-medium">{humanize(c.action_type)}</span> — {c.proposed_action}</dd>
          {relevantParameters(c.action_type, c.parameters).length > 0 && (<><dt className="font-medium text-muted-foreground">Action parameters</dt>
            <dd><ul className="flex flex-wrap gap-1">{relevantParameters(c.action_type, c.parameters).map(([k, v]) => (
              <li key={k}><Badge>{PARAMETER_LABELS[k]}: <span className="tabular-nums">{v}</span></Badge></li>))}</ul></dd></>)}
          <dt className="font-medium text-muted-foreground">Confidence</dt><dd className="tabular-nums">{percent(c.confidence)}</dd>
          {c.key_factors && c.key_factors.length > 0 && (<><dt className="font-medium text-muted-foreground">Key factors</dt>
            <dd><ul className="flex flex-wrap gap-1">{c.key_factors.map((f) => <li key={f}><Badge>{f}</Badge></li>)}</ul></dd></>)}
        </dl>
      )}
      {action && (
        <div className={`mt-3 rounded-md border p-3 text-sm ${action.status === "executed" ? "border-success/40" : "border-danger/40"}`}>
          <p className="font-semibold">{action.status === "executed" ? `Executed: ${action.summary}` : action.status === "blocked" ? "Blocked by guardrails" : `${humanize(action.status)}: ${actionSummary(action.summary)}`}</p>
          {action.guardrail_violations.length > 0 && <ul className="mt-1 list-disc pl-5">{action.guardrail_violations.map((v) => <li key={v}>{v}</li>)}</ul>}
          <p className="mt-1 text-xs text-muted-foreground">{reviewerLabel(action.status)} {action.approved_by} · {formatDate(action.created_at)}</p>
        </div>
      )}
      {canAct && (report.status === "pending_review" || report.status === "analysis_failed") && (
        <div className="mt-4 flex flex-wrap gap-2 border-t border-border pt-3">
          {report.status === "pending_review" && !report.llm_error && <button className="btn-success" onClick={() => onAction({ kind: "approve", report })}>Approve &amp; execute</button>}
          {report.status === "pending_review" && !report.llm_error && <button className="btn-danger" onClick={() => onAction({ kind: "reject", report })}>Reject &amp; re-analyse</button>}
          {!report.llm_error && <button className="btn-secondary" onClick={() => onAction({ kind: "edit", report })}>Modify</button>}
          {report.status === "analysis_failed" && <button className="btn-secondary" onClick={() => onAction({ kind: "retry", report })}>Re-run analysis</button>}
        </div>
      )}
    </article>
  );
}

export default function TicketPage() {
  const { id } = useParams<{ id: string }>();
  const { session } = useAuth();
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(() => api.ticket(id), [id]);
  const [pending, setPending] = useState<Pending>(null);
  const [live, setLive] = useState(false);
  const [health, setHealth] = useState<HealthInfo | null>(null);

  useEffect(() => {
    let active = true;
    api.health().then((h) => { if (active) setHealth(h); }).catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => subscribe((e) => { if (Number(e.data.ticket_id) === Number(id)) reload(); }, setLive), [id, reload]);

  const user = session?.user;
  const canAct = (r: Report) => !!user && (user.role === "admin" || (user.role === "department_worker" && user.department_id === r.department_id));

  const confirm = async (reason: string) => {
    if (!pending) return;
    const { kind, report } = pending;
    setPending(null);
    try {
      if (kind === "approve") await api.approve(report.id);
      if (kind === "reject") await api.reject(report.id, reason);
      if (kind === "retry") await api.retry(report.id);
      toast("success", kind === "approve" ? "Report approved and sent to the execution agent." : "Report sent back for re-analysis.");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Action failed");
    }
    reload();
  };

  const saveEdit = async (content: ReportContent) => {
    if (!pending) return;
    const { report } = pending;
    setPending(null);
    try {
      await api.edit(report.id, content);
      toast("success", "Report updated. It is back in the review queue as a new version.");
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Update failed");
    }
    reload();
  };

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading && !data) return <div className="space-y-3"><Skeleton className="h-10 w-64" /><Skeleton className="h-40" /><Skeleton className="h-40" /></div>;
  if (!data) return null;
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <Link href="/tickets" className="btn-secondary px-2" aria-label="Back to tickets"><ArrowLeft className="h-4 w-4" aria-hidden="true" /></Link>
        <h1 className="text-2xl font-semibold">{ticketRef(data.id)}</h1>
        <StatusBadge status={data.status} />
        <RiskBadge level={data.highest_risk} />
        <SlaBadge status={data.sla_status} remaining={data.sla_remaining_minutes} />
        <div className="flex flex-wrap gap-2" role="group" aria-label="Compliance exports">
          <ExportButton path={`/tickets/${data.id}/export?format=json`} filename={`sentinels-dossier-TKT-${String(data.id).padStart(4, "0")}.json`} label="Export JSON" />
          <ExportButton path={`/tickets/${data.id}/export?format=html`} filename={`sentinels-dossier-TKT-${String(data.id).padStart(4, "0")}.html`} label="Printable Dossier (HTML)" openInTab />
        </div>
        <span className="ml-auto text-xs text-muted-foreground" role="status">{live ? "● Live updates on" : "Live updates reconnecting…"}</span>
      </div>
      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <aside className="space-y-4">
          <section className="card p-4 text-sm">
            <h2 className="mb-2 font-semibold">Event</h2>
            <dl className="grid grid-cols-[7rem_1fr] gap-y-1">
              <dt className="text-muted-foreground">Type</dt><dd>{EVENT_TYPES[data.event_type]}</dd>
              <dt className="text-muted-foreground">Submitted</dt><dd>{formatDate(data.created_at)}</dd>
              <dt className="text-muted-foreground">By</dt><dd>{data.created_by}</dd>
            </dl>
            <p className="mt-3 whitespace-pre-wrap rounded-md bg-muted p-3 text-sm leading-relaxed">{data.details}</p>
          </section>
          {data.customer && (
            <section className="card p-4 text-sm">
              <h2 className="mb-2 font-semibold">Customer</h2>
              <dl className="grid grid-cols-[7rem_1fr] gap-y-1">
                <dt className="text-muted-foreground">Name</dt><dd><Link href={`/customers/${encodeURIComponent(data.customer.id)}`} className="text-primary hover:underline">{data.customer.name}</Link></dd>
                <dt className="text-muted-foreground">Segment</dt><dd>{data.customer.segment} · {data.customer.sector}</dd>
                <dt className="text-muted-foreground">Exposure</dt><dd>{formatTnd(data.customer.loan_size)}</dd>
                <dt className="text-muted-foreground">IFRS 9 stage</dt><dd>Stage {data.customer.risk_stage}</dd>
                <dt className="text-muted-foreground">Provisioning</dt><dd>{data.customer.provisioning_rate}%</dd>
                <dt className="text-muted-foreground">Watchlist</dt><dd>{data.customer.on_watchlist ? "Yes" : "No"}</dd>
              </dl>
            </section>
          )}
          <section className="card p-4 text-sm">
            <h2 className="mb-2 font-semibold">Routed departments</h2>
            <ul className="space-y-1">{data.target_departments.map((d) => <li key={d}>{DEPARTMENTS[d] ?? d}</li>)}</ul>
          </section>
        </aside>
        <section aria-label="Department reports" className="space-y-4">
          {data.reports.length === 0 && <div className="card p-6 text-sm text-muted-foreground" aria-busy="true">Agents are analysing this event…</div>}
          {data.reports.map((r) => <ReportCard key={r.id} report={r} canAct={canAct(r)} activeModel={health?.llm_model} onAction={setPending} />)}
        </section>
      </div>
      <ConfirmDialog
        open={!!pending && pending.kind !== "edit"}
        title={pending?.kind === "approve" ? "Approve and execute?" : pending?.kind === "reject" ? "Reject this report?" : "Re-run analysis?"}
        description={pending?.kind === "approve"
          ? "The execution agent will apply this action after deterministic policy checks. This decision is recorded in the audit trail under your name."
          : "The agent will rewrite the report. Your decision is recorded in the audit trail."}
        confirmLabel={pending?.kind === "approve" ? "Approve & execute" : pending?.kind === "reject" ? "Reject" : "Re-run analysis"}
        tone={pending?.kind === "reject" ? "danger" : "primary"}
        requireReason={pending?.kind === "reject"}
        onConfirm={confirm}
        onCancel={() => setPending(null)}
      />
      <EditReportDialog report={pending?.kind === "edit" ? pending.report : null} onSave={saveEdit} onCancel={() => setPending(null)} />
    </>
  );
}
