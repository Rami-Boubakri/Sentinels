"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { PageHeader, Stat } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { BarChart, CoverageBar, StageBadge } from "@/features/customers/charts";
import { formatTnd } from "@/lib/format";

const PAGE_SIZE = 20;
const STAGE_TONE = { 1: "success", 2: "warning", 3: "danger" } as const;

export default function CustomersPage() {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [stage, setStage] = useState("");
  const [segment, setSegment] = useState("");
  const [region, setRegion] = useState("");

  const list = useAsync(() => {
    const p = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
    if (search.trim()) p.set("search", search.trim());
    if (stage) p.set("stage", stage);
    if (segment) p.set("segment", segment);
    if (region) p.set("region", region);
    return api.customers(p);
  }, [page, search, stage, segment, region]);
  const analytics = useAsync(() => api.customerAnalytics(), []);

  const data = list.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const pf = analytics.data?.portfolio;
  const filtered = Boolean(search.trim() || stage || segment || region);
  const resetFilters = () => { setSearch(""); setStage(""); setSegment(""); setRegion(""); setPage(1); };

  return (
    <>
      <PageHeader title="Customers" description="Customer 360 risk profiles and portfolio exposure analytics across IFRS 9 stages, segments and regions." />

      {analytics.error && <ErrorState message={analytics.error} onRetry={analytics.reload} />}
      {analytics.loading && !analytics.data && (
        <div aria-hidden="true">
          <div className="mb-4 grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[6.5rem]" />)}</div>
          <div className="mb-6 grid gap-4 lg:grid-cols-2"><Skeleton className="h-44" /><Skeleton className="h-44" /><Skeleton className="h-36 lg:col-span-2" /></div>
        </div>
      )}
      {pf && analytics.data && (
        <>
          <section aria-label="Portfolio key indicators" className="mb-4 grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-4">
            <Stat label="Total corporate exposure" value={formatTnd(pf.total_exposure)} hint={`${pf.customer_count} customers · provisions ≈ ${formatTnd(pf.estimated_provisions)}`} />
            <Stat label="Stage 2 + 3 / watchlist share" value={pf.watchlist_share_pct == null ? "—" : `${pf.watchlist_share_pct.toFixed(1)}%`} hint={`${pf.watchlist_count} customers · ${formatTnd(pf.watchlist_exposure)} exposure`} />
            <Stat label="Avg collateral coverage" value={pf.average_collateral_coverage_pct == null ? "—" : `${pf.average_collateral_coverage_pct.toFixed(1)}%`} hint={pf.collateral_coverage_pct == null ? undefined : `${pf.collateral_coverage_pct.toFixed(1)}% weighted by exposure`} />
            <Stat label="Open risk tickets" value={pf.open_ticket_count} hint={pf.average_days_past_due == null ? "No DPD reported yet" : `Average ${pf.average_days_past_due} days past due`} />
          </section>
          <section aria-label="Portfolio charts" className="mb-6 grid gap-4 lg:grid-cols-2">
            <BarChart
              title="Exposure by IFRS 9 stage"
              data={analytics.data.by_stage.map((g) => ({
                label: `Stage ${g.key}`,
                value: g.total_exposure,
                hint: `${g.customer_count} cust.`,
                tone: STAGE_TONE[Number(g.key) as 1 | 2 | 3] ?? "primary",
              }))}
            />
            <BarChart
              title="Exposure by region"
              data={analytics.data.by_region.map((g) => ({
                label: String(g.key),
                value: g.total_exposure,
                hint: g.average_days_past_due == null ? `${g.customer_count} cust.` : `Ø ${g.average_days_past_due} DPD`,
              }))}
            />
            <div className="lg:col-span-2">
              <BarChart
                title="Exposure by segment"
                data={analytics.data.by_segment.map((g) => ({
                  label: g.key === "GGEI" ? "GGEI (large corporates)" : g.key === "TPME" ? "TPME (SMEs)" : String(g.key),
                  value: g.total_exposure,
                  hint: `${g.customer_count} cust. · ${g.open_ticket_count} open tickets`,
                }))}
              />
            </div>
          </section>
        </>
      )}

      <form className="mb-4 flex flex-wrap items-end gap-3" role="search" aria-label="Customer filters" onSubmit={(e) => e.preventDefault()}>
        <div className="w-full sm:w-auto">
          <label htmlFor="c-search" className="mb-1 block text-xs font-medium text-muted-foreground">Search by name or customer ID</label>
          <input id="c-search" type="search" className="input w-full sm:w-64" placeholder="e.g. Samir or CUST-SAM" value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="c-stage" className="mb-1 block text-xs font-medium text-muted-foreground">IFRS 9 stage</label>
          <select id="c-stage" className="input w-full sm:w-40" value={stage} onChange={(e) => { setStage(e.target.value); setPage(1); }}>
            <option value="">All stages</option>
            {[1, 2, 3].map((s) => <option key={s} value={s}>Stage {s}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="c-segment" className="mb-1 block text-xs font-medium text-muted-foreground">Segment</label>
          <select id="c-segment" className="input w-full sm:w-44" value={segment} onChange={(e) => { setSegment(e.target.value); setPage(1); }}>
            <option value="">All segments</option>
            {(data?.filters.segments ?? ["GGEI", "TPME"]).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div className="w-full sm:w-auto">
          <label htmlFor="c-region" className="mb-1 block text-xs font-medium text-muted-foreground">Region</label>
          <select id="c-region" className="input w-full sm:w-40" value={region} onChange={(e) => { setRegion(e.target.value); setPage(1); }}>
            <option value="">All regions</option>
            {(data?.filters.regions ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        {filtered && <button type="button" className="btn-secondary" onClick={resetFilters}>Clear filters</button>}
      </form>

      {list.error && <ErrorState message={list.error} onRetry={list.reload} />}
      {list.loading && !data && <Skeleton className="h-64" />}
      {data && data.items.length === 0 && (
        <EmptyState title="No customers match these filters">
          {filtered ? <button type="button" className="text-primary underline" onClick={resetFilters}>Clear filters</button> : "No customers are registered yet."}
        </EmptyState>
      )}
      {data && data.items.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">Customers, page {page} of {pages}</caption>
            <thead>
              <tr>
                <th scope="col">Customer</th>
                <th scope="col" className="hidden md:table-cell">Segment / region</th>
                <th scope="col">IFRS 9</th>
                <th scope="col" className="text-right">Exposure</th>
                <th scope="col" className="hidden lg:table-cell">Collateral coverage</th>
                <th scope="col" className="hidden text-right sm:table-cell">DPD</th>
                <th scope="col" className="text-right">Open tickets</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((c) => (
                <tr key={c.id}>
                  <td>
                    <Link href={`/customers/${encodeURIComponent(c.id)}`} className="font-medium text-primary hover:underline">{c.name}</Link>
                    <div className="text-xs text-muted-foreground">{c.id}<span className="md:hidden"> · {c.segment} · {c.region}</span></div>
                  </td>
                  <td className="hidden md:table-cell">{c.segment}<div className="text-xs text-muted-foreground">{c.region} · {c.sector}</div></td>
                  <td><StageBadge stage={c.risk_stage} />{c.on_watchlist && <div className="mt-1 text-xs text-muted-foreground">Watchlist</div>}</td>
                  <td className="whitespace-nowrap text-right tabular-nums">{formatTnd(c.loan_size)}</td>
                  <td className="hidden w-56 lg:table-cell"><CoverageBar pct={c.collateral_coverage_pct} label={`Collateral coverage for ${c.name}`} /></td>
                  <td className="hidden text-right tabular-nums sm:table-cell">{c.days_past_due ?? "—"}</td>
                  <td className="text-right tabular-nums">{c.open_ticket_count}<span className="text-xs text-muted-foreground"> / {c.total_ticket_count}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav aria-label="Pagination" className="flex items-center justify-between border-t border-border px-3 py-2 text-sm">
            <span className="text-muted-foreground">{data.total} customers · page {page} of {pages}{filtered ? ` · filtered exposure ${formatTnd(data.summary.total_exposure)}` : ""}</span>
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
