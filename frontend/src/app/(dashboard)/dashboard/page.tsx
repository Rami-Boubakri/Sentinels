"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { Distribution, PageHeader, Stat } from "@/components/ui/stat";
import { ErrorState, Skeleton } from "@/components/ui/feedback";
import { DEPARTMENTS } from "@/lib/format";

export default function DashboardPage() {
  const { data, error, loading, reload } = useAsync(() => api.unified(), []);
  return (
    <>
      <PageHeader title="Risk overview" description="Live portfolio of tickets, agent reports and executed actions." />
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <div className="grid gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>}
      {data && (
        <div className="space-y-6">
          <section aria-label="Key indicators" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Stat label="Open tickets" value={data.tickets.open} hint={`${data.tickets.total} total`} />
            <Stat label="Pending review" value={data.reports.pending_review} hint="Reports awaiting a human decision" />
            <Stat label="Failed analyses" value={data.reports.failed} hint="Need retry or manual edit" />
            <Stat label="Watchlist" value={data.watchlist} hint="Customers under monitoring" />
            <Stat label="Quarantined inputs" value={data.quarantine_open} hint="Blocked by the security layer" />
          </section>
          <section className="grid gap-4 lg:grid-cols-2">
            <div className="card p-4">
              <h2 className="mb-3 text-sm font-semibold">Risk distribution of agent reports</h2>
              <Distribution data={data.risk_distribution} order={["low", "medium", "high", "critical"]} />
            </div>
            <div className="card p-4">
              <h2 className="mb-3 text-sm font-semibold">Execution outcomes</h2>
              <p className="text-sm text-muted-foreground">
                <span className="font-semibold text-foreground tabular-nums">{data.actions.executed ?? 0}</span> executed ·{" "}
                <span className="font-semibold text-foreground tabular-nums">{data.actions.blocked ?? 0}</span> blocked by guardrails
              </p>
            </div>
          </section>
          <section className="card overflow-x-auto">
            <table className="table-base">
              <caption className="sr-only">Report workload per department</caption>
              <thead><tr><th scope="col">Department</th><th scope="col">Pending</th><th scope="col">Executed</th><th scope="col">Blocked</th><th scope="col">Failed</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
              <tbody>
                {data.departments.map((d) => (
                  <tr key={d.id}>
                    <td className="font-medium">{DEPARTMENTS[d.id] ?? d.name}</td>
                    <td className="tabular-nums">{d.by_status.pending_review ?? 0}</td>
                    <td className="tabular-nums">{d.by_status.executed ?? 0}</td>
                    <td className="tabular-nums">{d.by_status.blocked ?? 0}</td>
                    <td className="tabular-nums">{d.by_status.analysis_failed ?? 0}</td>
                    <td><Link className="text-primary underline-offset-2 hover:underline" href={`/departments/${d.id}`}>View<span className="sr-only"> {DEPARTMENTS[d.id]}</span></Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </>
  );
}
