"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/features/auth/auth-provider";
import { defaultHomeForUser } from "@/lib/session";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { Distribution, PageHeader, Stat } from "@/components/ui/stat";
import { ErrorState, Skeleton } from "@/components/ui/feedback";
import { SlaBadge } from "@/components/ui/badge";
import { DEPARTMENTS } from "@/lib/format";

export default function DashboardPage() {
  const { session } = useAuth();
  const router = useRouter();
  const isDeptWorker = session?.user.role === "department_worker";
  const target = session ? defaultHomeForUser(session.user) : "/dashboard";

  useEffect(() => {
    if (isDeptWorker) {
      router.replace(target);
    }
  }, [isDeptWorker, router, target]);

  if (isDeptWorker) {
    return (
      <div className="space-y-4" role="status" aria-busy="true">
        <PageHeader title="Redirecting to your department" description="Opening your department workspace…" />
        <div className="grid gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>
      </div>
    );
  }

  return <UnifiedDashboard />;
}

function UnifiedDashboard() {
  const { data, error, loading, reload } = useAsync(() => api.unified(), []);
  return (
    <>
      <PageHeader title="Risk overview" description="Live portfolio of tickets, agent reports and executed actions." />
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <div className="grid gap-4 md:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>}
      {data && (
        <div className="space-y-6">
          <section aria-label="Key indicators" className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-5">
            <Stat label="Open tickets" value={data.tickets.open} hint={`${data.tickets.total} total`} />
            <Stat label="Pending review" value={data.reports.pending_review} hint="Reports awaiting a human decision" />
            <Stat label="Failed analyses" value={data.reports.failed} hint="Need retry or manual edit" />
            <Stat label="Watchlist" value={data.watchlist} hint="Customers under monitoring" />
            <Stat label="Quarantined inputs" value={data.quarantine_open} hint="Blocked by the security layer" />
          </section>
          {data.sla && (
            <section aria-labelledby="sla-heading" className="card p-4">
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2 id="sla-heading" className="text-sm font-semibold">SLA compliance</h2>
                <p className="text-xs text-muted-foreground">Deadlines: 4 h for defaults, 24 h for early warnings, 48 h otherwise.</p>
              </div>
              <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                {([
                  ["on_track", "/tickets?sla=on_track"],
                  ["at_risk", "/tickets?sla=at_risk"],
                  ["breached", "/tickets?sla=breached"],
                  ["met", "/tickets?sla=met"],
                ] as const).map(([key, href]) => (
                  <li key={key}>
                    <Link href={href} className="flex items-center justify-between gap-2 rounded-md border border-border p-3 hover:bg-muted">
                      <SlaBadge status={key} />
                      <span className="text-xl font-semibold tabular-nums">{data.sla?.[key] ?? 0}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}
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
              <thead><tr><th scope="col">Department</th><th scope="col" className="text-right">Pending</th><th scope="col" className="text-right">Executed</th><th scope="col" className="hidden text-right sm:table-cell">Blocked</th><th scope="col" className="hidden text-right sm:table-cell">Failed</th></tr></thead>
              <tbody>
                {data.departments.map((d) => (
                  <tr key={d.id}>
                    <td className="font-medium"><Link className="text-primary underline-offset-2 hover:underline" href={`/departments/${d.id}`}>{DEPARTMENTS[d.id] ?? d.name}</Link></td>
                    <td className="text-right tabular-nums">{d.by_status.pending_review ?? 0}</td>
                    <td className="text-right tabular-nums">{d.by_status.executed ?? 0}</td>
                    <td className="hidden text-right tabular-nums sm:table-cell">{d.by_status.blocked ?? 0}</td>
                    <td className="hidden text-right tabular-nums sm:table-cell">{d.by_status.analysis_failed ?? 0}</td>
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
