"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { PageHeader } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { RiskBadge, SlaBadge, StatusBadge } from "@/components/ui/badge";
import { EVENT_TYPES, formatDate, ticketRef } from "@/lib/format";
import type { TicketSummary } from "@/lib/types";

const PAGE_SIZE = 20;
const RISK_RANK: Record<string, number> = { low: 0, medium: 1, high: 2, critical: 3 };
type SortKey = "id" | "customer_name" | "highest_risk" | "status";

export default function TicketsPage() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [eventType, setEventType] = useState("");
  // Deep link from the dashboard SLA cards, e.g. /tickets?sla=breached
  const [sla, setSla] = useState(() => {
    if (typeof window === "undefined") return "";
    const v = new URLSearchParams(window.location.search).get("sla") ?? "";
    return ["on_track", "at_risk", "breached", "met"].includes(v) ? v : "";
  });
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "id", dir: -1 });
  const { data, error, loading, reload } = useAsync(() => {
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (status) p.set("status", status);
    if (eventType) p.set("event_type", eventType);
    if (sla) p.set("sla_status", sla);
    return api.tickets(p);
  }, [page, status, eventType, sla]);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = (data?.items ?? []).filter((t) => !q || t.customer_name.toLowerCase().includes(q) || ticketRef(t.id).toLowerCase().includes(q));
    const val = (t: TicketSummary) => (sort.key === "highest_risk" ? RISK_RANK[t.highest_risk ?? ""] ?? -1 : t[sort.key]);
    return [...filtered].sort((a, b) => (val(a) > val(b) ? 1 : val(a) < val(b) ? -1 : 0) * sort.dir);
  }, [data, query, sort]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  const header = (key: SortKey, label: string, className?: string) => (
    <th scope="col" className={className} aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
      <button className="inline-flex items-center gap-1 uppercase" onClick={() => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : 1 }))}>
        {label}
        {sort.key === key && (sort.dir === 1 ? <ArrowUp className="h-3 w-3" aria-hidden="true" /> : <ArrowDown className="h-3 w-3" aria-hidden="true" />)}
      </button>
    </th>
  );

  return (
    <>
      <PageHeader title="Tickets" description="Every event that passed the security layer, with its orchestration status." />
      <div className="mb-4 flex flex-wrap items-end gap-3" role="search">
        <div className="w-full sm:w-auto">
          <label htmlFor="q" className="mb-1 block text-xs font-medium text-muted-foreground">Search this page</label>
          <input id="q" className="input w-full sm:w-56" placeholder="Customer or ticket ref" value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="status" className="mb-1 block text-xs font-medium text-muted-foreground">Status</label>
          <select id="status" className="input w-full sm:w-48" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
            <option value="">All statuses</option>
            {["analyzing", "awaiting_review", "closed", "failed"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="etype" className="mb-1 block text-xs font-medium text-muted-foreground">Event type</label>
          <select id="etype" className="input w-full sm:w-56" value={eventType} onChange={(e) => { setEventType(e.target.value); setPage(1); }}>
            <option value="">All event types</option>
            {Object.entries(EVENT_TYPES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="sla" className="mb-1 block text-xs font-medium text-muted-foreground">SLA status</label>
          <select id="sla" className="input w-full sm:w-44" value={sla} onChange={(e) => { setSla(e.target.value); setPage(1); }}>
            <option value="">All SLA statuses</option>
            <option value="on_track">On track</option>
            <option value="at_risk">At risk</option>
            <option value="breached">Breached</option>
            <option value="met">Met</option>
          </select>
        </div>
      </div>
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <Skeleton className="h-64" />}
      {data && rows.length === 0 && <EmptyState title="No tickets found">Adjust the filters or submit a new event.</EmptyState>}
      {data && rows.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Tickets, page {page} of {pages}</caption>
            <thead><tr>{header("id", "Ticket")}{header("customer_name", "Customer")}<th scope="col" className="hidden md:table-cell">Event</th>{header("highest_risk", "Risk")}<th scope="col" className="hidden text-right lg:table-cell">Reviewed</th>{header("status", "Status", "hidden md:table-cell")}<th scope="col">SLA</th><th scope="col" className="hidden lg:table-cell">Created</th></tr></thead>
            <tbody>
              {rows.map((t) => (
                <tr key={t.id}>
                  <td><Link href={`/tickets/${t.id}`} className="whitespace-nowrap font-medium text-primary hover:underline">{ticketRef(t.id)}</Link></td>
                  <td>{t.customer_name}<div className="text-xs text-muted-foreground"><span className="hidden md:inline">{t.customer_id}</span><span className="md:hidden">{EVENT_TYPES[t.event_type] ?? t.event_type}</span></div></td>
                  <td className="hidden md:table-cell">{EVENT_TYPES[t.event_type] ?? t.event_type}</td>
                  <td><div className="flex flex-col items-start gap-1"><RiskBadge level={t.highest_risk} /><span className="md:hidden"><StatusBadge status={t.status} /></span></div></td>
                  <td className="hidden text-right tabular-nums lg:table-cell">{t.reviewed_count}/{t.report_count}</td>
                  <td className="hidden md:table-cell"><StatusBadge status={t.status} /></td>
                  <td><SlaBadge status={t.sla_status} remaining={t.sla_remaining_minutes} /></td>
                  <td className="hidden whitespace-nowrap text-muted-foreground lg:table-cell">{formatDate(t.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav aria-label="Pagination" className="flex items-center justify-between border-t border-border px-3 py-2 text-sm">
            <span className="text-muted-foreground">{data.total} tickets · page {page} of {pages}</span>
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
