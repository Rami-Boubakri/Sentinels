"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { Stat } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge, RiskBadge, StatusBadge } from "@/components/ui/badge";
import { CoverageBar, StageBadge } from "@/features/customers/charts";
import { actionSummary, reviewerLabel } from "@/lib/audit-labels";
import { DEPARTMENTS, EVENT_TYPES, formatDate, formatTnd, humanize, ticketRef } from "@/lib/format";

export default function CustomerDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useAsync(() => api.customer(id), [id]);

  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (loading && !data) {
    // Render the page heading immediately so the largest paint does not wait for the API response.
    return (
      <>
        <div className="mb-6 flex flex-wrap items-center gap-3">
          <Link href="/customers" className="btn-secondary px-2" aria-label="Back to customers"><ArrowLeft className="h-4 w-4" aria-hidden="true" /></Link>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Customer 360 profile</h1>
            <p className="text-sm text-muted-foreground">{id}</p>
          </div>
        </div>
        <div className="space-y-3" role="status" aria-label="Loading customer profile">
          <div className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[6.5rem]" />)}</div>
          <Skeleton className="h-64" />
        </div>
      </>
    );
  }
  if (!data) return null;
  const c = data.customer;

  return (
    <>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <Link href="/customers" className="btn-secondary px-2" aria-label="Back to customers"><ArrowLeft className="h-4 w-4" aria-hidden="true" /></Link>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{c.name}</h1>
          <p className="text-sm text-muted-foreground">{c.id} · {c.segment} · {c.sector} · {c.region}</p>
        </div>
        <StageBadge stage={c.risk_stage} />
        {c.on_watchlist && <Badge tone="warning">Watchlist</Badge>}
        {c.recovery_status && c.recovery_status !== "none" && <Badge tone="info">Recovery: {humanize(c.recovery_status)}</Badge>}
      </div>

      <section aria-label="Customer key indicators" className="mb-6 grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
        <Stat label="Outstanding exposure" value={formatTnd(c.loan_size)} hint={`Credit limit ${formatTnd(c.credit_limit)}`} />
        <Stat label="Collateral value" value={formatTnd(c.collateral_value)} hint={c.collateral_coverage_pct == null ? "Coverage n/a" : `${c.collateral_coverage_pct.toFixed(1)}% coverage`} />
        <Stat label="Days past due" value={c.days_past_due ?? "—"} hint="Latest reported DPD" />
        <Stat label="Provisioning rate" value={`${c.provisioning_rate}%`} hint={`≈ ${formatTnd((c.loan_size * c.provisioning_rate) / 100)} provision`} />
      </section>

      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <aside className="space-y-4">
          <section className="card p-4 text-sm" aria-labelledby="cov-title">
            <h2 id="cov-title" className="mb-3 font-semibold">Exposure vs collateral</h2>
            <CoverageBar pct={c.collateral_coverage_pct} label={`Collateral coverage for ${c.name}`} />
            <dl className="mt-3 grid grid-cols-2 gap-y-1">
              <dt className="text-muted-foreground">Coverage ratio</dt>
              <dd className="text-right tabular-nums">{c.collateral_coverage_ratio == null ? "—" : c.collateral_coverage_ratio.toFixed(2)}</dd>
              <dt className="text-muted-foreground">Limit utilisation</dt>
              <dd className="text-right tabular-nums">{c.utilisation_pct == null ? "—" : `${c.utilisation_pct.toFixed(1)}%`}</dd>
            </dl>
          </section>
          <section className="card p-4 text-sm" aria-labelledby="profile-title">
            <h2 id="profile-title" className="mb-2 font-semibold">Profile</h2>
            <dl className="grid grid-cols-[8rem_1fr] gap-y-1">
              <dt className="text-muted-foreground">Segment</dt><dd>{c.segment}</dd>
              <dt className="text-muted-foreground">Sector</dt><dd>{c.sector || "—"}</dd>
              <dt className="text-muted-foreground">Region</dt><dd>{c.region || "—"}</dd>
              <dt className="text-muted-foreground">IFRS 9 stage</dt><dd>Stage {c.risk_stage}</dd>
              <dt className="text-muted-foreground">Watchlist</dt><dd>{c.on_watchlist ? "Yes" : "No"}</dd>
              <dt className="text-muted-foreground">Recovery status</dt><dd>{humanize(c.recovery_status)}</dd>
              <dt className="text-muted-foreground">Open tickets</dt><dd className="tabular-nums">{c.open_ticket_count} of {c.total_ticket_count}</dd>
            </dl>
          </section>
        </aside>

        <div className="space-y-6">
          <section aria-labelledby="tickets-title">
            <h2 id="tickets-title" className="mb-3 font-semibold">Linked tickets and department reports</h2>
            {data.tickets.length === 0 ? (
              <EmptyState title="No tickets for this customer">Events submitted for this customer will appear here.</EmptyState>
            ) : (
              <ol className="relative space-y-4 border-l border-border pl-5">
                {data.tickets.map((t) => {
                  const reports = data.reports.filter((r) => r.ticket_id === t.id);
                  return (
                    <li key={t.id} className="relative">
                      <span aria-hidden="true" className="absolute -left-[1.6rem] top-4 h-3 w-3 rounded-full border-2 border-card bg-primary" />
                      <article className="card p-4">
                        <header className="flex flex-wrap items-center gap-2">
                          <Link href={`/tickets/${t.id}`} className="font-semibold text-primary hover:underline">{ticketRef(t.id)}</Link>
                          <span className="text-sm">{EVENT_TYPES[t.event_type] ?? humanize(t.event_type)}</span>
                          <StatusBadge status={t.status} />
                          <time dateTime={t.created_at} className="ml-auto text-xs text-muted-foreground">{formatDate(t.created_at)}</time>
                        </header>
                        {reports.length > 0 && (
                          <ul className="mt-3 divide-y divide-border text-sm" aria-label={`Department reports for ${ticketRef(t.id)}`}>
                            {reports.map((r) => (
                              <li key={r.id} className="flex flex-wrap items-center gap-2 py-2">
                                <span className="min-w-40 font-medium">{DEPARTMENTS[r.department_id] ?? r.department_id}</span>
                                <RiskBadge level={r.risk_level} />
                                <StatusBadge status={r.status} />
                                <span className="text-xs text-muted-foreground">v{r.version}{r.human_edited ? " · human edited" : ""}{r.reviewed_by ? ` · reviewed by ${r.reviewed_by}` : ""}</span>
                                <Link href={`/tickets/${t.id}`} className="ml-auto text-xs text-primary hover:underline" aria-label={`Open ticket ${ticketRef(t.id)}, ${DEPARTMENTS[r.department_id] ?? r.department_id} report`}>Open ticket<span className="sr-only"> {ticketRef(t.id)}, {DEPARTMENTS[r.department_id] ?? r.department_id} report</span></Link>
                              </li>
                            ))}
                          </ul>
                        )}
                      </article>
                    </li>
                  );
                })}
              </ol>
            )}
          </section>

          <section aria-labelledby="actions-title">
            <h2 id="actions-title" className="mb-3 font-semibold">Executed and blocked actions</h2>
            {data.actions.length === 0 ? (
              <EmptyState title="No execution actions yet" />
            ) : (
              <div className="card overflow-x-auto">
                <table className="table-base">
                  <caption className="sr-only">Execution actions for {c.name}</caption>
                  <thead><tr><th scope="col">Action</th><th scope="col" className="hidden sm:table-cell">Department</th><th scope="col">Outcome</th><th scope="col" className="hidden md:table-cell">Ticket</th><th scope="col" className="hidden lg:table-cell">Date</th></tr></thead>
                  <tbody>
                    {data.actions.map((a) => (
                      <tr key={a.id}>
                        <td><span className="font-medium">{humanize(a.action_type)}</span><div className="text-xs text-muted-foreground">{actionSummary(a.summary)}</div>
                          {a.guardrail_violations.length > 0 && <ul className="mt-1 list-disc pl-4 text-xs text-danger">{a.guardrail_violations.map((v) => <li key={v}>{v}</li>)}</ul>}
                        </td>
                        <td className="hidden sm:table-cell">{DEPARTMENTS[a.department_id] ?? a.department_id}</td>
                        <td><StatusBadge status={a.status} /><div className="text-xs text-muted-foreground">{reviewerLabel(a.status)} {a.approved_by}</div></td>
                        <td className="hidden md:table-cell"><Link href={`/tickets/${a.ticket_id}`} className="text-primary hover:underline">{ticketRef(a.ticket_id)}</Link></td>
                        <td className="hidden whitespace-nowrap text-muted-foreground lg:table-cell">{formatDate(a.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </div>
    </>
  );
}
