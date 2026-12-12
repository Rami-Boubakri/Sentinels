"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { Distribution, PageHeader, Stat } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { RiskBadge, StatusBadge } from "@/components/ui/badge";
import { DEPARTMENTS, humanize, percent, ticketRef } from "@/lib/format";
import type { Report } from "@/lib/types";
import { request } from "@/lib/api";

export default function DepartmentPage() {
  const { id } = useParams<{ id: string }>();
  const stats = useAsync(() => api.department(id), [id]);
  const queue = useAsync(() => request<Report[]>(`/reports?department_id=${id}&status=pending_review`), [id]);
  return (
    <>
      <PageHeader title={DEPARTMENTS[id] ?? "Department"} description="Department review queue and performance." />
      {stats.error && <ErrorState message={stats.error} onRetry={stats.reload} />}
      {!stats.error && (<>
      {stats.loading && !stats.data && <Skeleton className="h-24" />}
      {stats.data && (
        <div className="mb-6 grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
          <Stat label="Pending review" value={stats.data.reports.pending_review} />
          <Stat label="Total reports" value={stats.data.reports.total} />
          <Stat label="Actions executed" value={stats.data.actions.executed ?? 0} hint={`${stats.data.actions.blocked ?? 0} blocked`} />
          <Stat label="Avg. agent confidence" value={percent(stats.data.average_confidence)} />
          <div className="card col-span-2 p-4 lg:col-span-4">
            <h2 className="mb-3 text-sm font-semibold">Risk distribution</h2>
            <Distribution data={stats.data.risk_distribution} order={["low", "medium", "high", "critical"]} />
          </div>
        </div>
      )}
      <h2 className="mb-2 text-lg font-semibold">Review queue</h2>
      {queue.error && <ErrorState message={queue.error} onRetry={queue.reload} />}
      {queue.data && queue.data.length === 0 && <EmptyState title="Queue is empty">No reports are waiting for your department.</EmptyState>}
      {queue.data && queue.data.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Reports pending review</caption>
            <thead><tr><th scope="col">Ticket</th><th scope="col">Risk</th><th scope="col">Proposed action</th><th scope="col">Confidence</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {queue.data.map((r) => (
                <tr key={r.id}>
                  <td><Link href={`/tickets/${r.ticket_id}`} className="font-medium text-primary hover:underline">{ticketRef(r.ticket_id)}</Link></td>
                  <td><RiskBadge level={r.risk_level} /></td>
                  <td>{humanize(r.action_type)}</td>
                  <td className="tabular-nums">{percent(r.confidence)}</td>
                  <td><StatusBadge status={r.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      </>)}
    </>
  );
}
