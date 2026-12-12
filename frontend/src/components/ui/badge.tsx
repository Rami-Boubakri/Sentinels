import { cn } from "@/lib/utils";
import { humanize } from "@/lib/format";

const TONES: Record<string, string> = {
  neutral: "bg-muted text-muted-foreground border-border",
  info: "bg-info/12 text-info border-info/30",
  success: "bg-success/12 text-success border-success/30",
  warning: "bg-warning/15 text-warning-foreground border-warning/40",
  danger: "bg-danger/12 text-danger border-danger/30",
  high: "bg-high/12 text-high border-high/35",
  critical: "bg-danger text-danger-foreground border-danger",
};

const STATUS_TONE: Record<string, keyof typeof TONES> = {
  pending_review: "warning", analysis_failed: "danger", reanalyzing: "info", validated: "info",
  executed: "success", blocked: "danger", routing: "info", analyzing: "info", awaiting_review: "warning",
  closed: "success", failed: "danger", quarantined: "danger", released: "success", dismissed: "neutral",
};

const RISK_TONE: Record<string, keyof typeof TONES> = { low: "success", medium: "warning", high: "high", critical: "critical" };

export function Badge({ tone = "neutral", children, className }: { tone?: keyof typeof TONES; children: React.ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold whitespace-nowrap", TONES[tone], className)}>
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{humanize(status)}</Badge>;
}

export function RiskBadge({ level }: { level: string | null }) {
  if (!level) return <span className="text-muted-foreground">—</span>;
  return (
    <Badge tone={RISK_TONE[level] ?? "neutral"}>
      <span aria-hidden="true">●</span> {humanize(level)}<span className="sr-only"> risk</span>
    </Badge>
  );
}
