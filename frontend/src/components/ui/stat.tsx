export function Stat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-lg border border-border bg-card p-4">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Distribution({ data, order }: { data: Record<string, number>; order: string[] }) {
  const total = Object.values(data).reduce((a, b) => a + b, 0);
  const colors: Record<string, string> = { low: "bg-success", medium: "bg-warning", high: "bg-danger/80", critical: "bg-danger" };
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-full bg-muted" role="img"
        aria-label={order.map((k) => `${k}: ${data[k] ?? 0}`).join(", ")}>
        {order.map((k) => (data[k] ? <div key={k} className={colors[k] ?? "bg-info"} style={{ width: `${(data[k] / total) * 100}%` }} /> : null))}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {order.map((k) => (
          <li key={k} className="flex items-center gap-1.5">
            <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${colors[k] ?? "bg-info"}`} />
            {k} <span className="font-semibold text-foreground tabular-nums">{data[k] ?? 0}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
