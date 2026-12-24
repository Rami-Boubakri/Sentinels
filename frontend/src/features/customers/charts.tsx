"use client";

import { formatTnd } from "@/lib/format";

export interface BarDatum {
  label: string;
  value: number;
  hint?: string;
  tone?: "primary" | "success" | "warning" | "danger";
}

const TONE: Record<NonNullable<BarDatum["tone"]>, string> = {
  primary: "bg-primary",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
};

/** Lightweight horizontal bar chart built with CSS only (no chart library). */
export function BarChart({ title, data, emptyLabel = "No data" }: { title: string; data: BarDatum[]; emptyLabel?: string }) {
  const max = Math.max(0, ...data.map((d) => d.value));
  return (
    <figure className="card p-4" aria-label={title}>
      <figcaption className="mb-3 text-sm font-semibold">{title}</figcaption>
      {data.length === 0 ? (
        <p className="text-sm text-muted-foreground">{emptyLabel}</p>
      ) : (
        <ul className="space-y-2.5">
          {data.map((d) => (
            <li key={d.label} className="grid grid-cols-[6.5rem_1fr_auto] items-center gap-3 text-sm">
              <span className="truncate text-muted-foreground" title={d.label}>{d.label}</span>
              <span className="h-3 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                <span
                  className={`block h-full rounded-full ${TONE[d.tone ?? "primary"]}`}
                  style={{ width: max > 0 ? `${Math.max(2, (d.value / max) * 100)}%` : "0%" }}
                />
              </span>
              <span className="text-right tabular-nums">
                <span className="font-semibold">{formatTnd(d.value)}</span>
                {d.hint && <span className="ml-1 text-xs text-muted-foreground">{d.hint}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </figure>
  );
}

export function StageBadge({ stage }: { stage: number }) {
  const tone = stage >= 3 ? "border-danger/40 bg-danger/12 text-danger" : stage === 2 ? "border-warning/50 bg-warning/15 text-warning-foreground" : "border-success/40 bg-success/12 text-success";
  return (
    <span className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold whitespace-nowrap ${tone}`}>
      Stage {stage}
    </span>
  );
}

/** Exposure vs collateral coverage bar; 100% marks full coverage, 80% the internal minimum. */
export function CoverageBar({ pct, label }: { pct: number | null; label: string }) {
  const width = pct == null ? 0 : Math.min(100, Math.max(0, pct));
  const tone = pct == null ? "bg-muted-foreground" : pct >= 100 ? "bg-success" : pct >= 80 ? "bg-warning" : "bg-danger";
  return (
    <div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct == null ? undefined : Math.round(pct)}
        aria-valuetext={pct == null ? "Not available" : `${pct.toFixed(1)} percent`}
        className="relative h-3 overflow-hidden rounded-full bg-muted"
      >
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${width}%` }} />
        <span aria-hidden="true" className="absolute inset-y-0 left-[80%] w-px bg-foreground/50" />
      </div>
      <p className="mt-1 flex justify-between text-xs text-muted-foreground">
        <span>{pct == null ? "Coverage not available" : `${pct.toFixed(1)}% collateral coverage`}</span>
        <span>80% minimum marker</span>
      </p>
    </div>
  );
}
