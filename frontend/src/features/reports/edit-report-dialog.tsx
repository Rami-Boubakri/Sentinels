"use client";

import { useEffect, useRef, useState } from "react";
import type { Report, ReportContent } from "@/lib/types";

const RISK_LEVELS = ["low", "medium", "high", "critical"];

/** Lets a reviewer correct an agent report before approving it. The backend re-validates the full schema. */
export function EditReportDialog({ report, onSave, onCancel }: {
  report: Report | null; onSave: (content: ReportContent) => void; onCancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState<ReportContent>({});
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (report && !d.open) d.showModal();
    if (!report && d.open) d.close();
  }, [report]);
  const value = { ...report?.content, ...draft };
  const set = (patch: ReportContent) => setDraft((prev) => ({ ...prev, ...patch }));
  return (
    <dialog ref={ref} onCancel={() => { setDraft({}); onCancel(); }} aria-labelledby="edit-title"
      className="m-auto w-[36rem] max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-card p-0 text-foreground shadow-2xl backdrop:bg-black/50">
      {report && (
        <form method="dialog" className="space-y-4 p-6" onSubmit={(e) => { e.preventDefault(); onSave(value); setDraft({}); }}>
          <h2 id="edit-title" className="text-lg font-semibold">Modify report</h2>
          <p className="text-sm text-muted-foreground">Your changes are versioned, marked as human edited and recorded in the audit trail.</p>
          <div className="space-y-1">
            <label htmlFor="edit-analysis" className="text-sm font-medium">Analysis</label>
            <textarea id="edit-analysis" className="input h-28" required minLength={10} maxLength={4000}
              value={value.analysis ?? ""} onChange={(e) => set({ analysis: e.target.value })} />
          </div>
          <div className="space-y-1">
            <label htmlFor="edit-action" className="text-sm font-medium">Proposed action</label>
            <textarea id="edit-action" className="input h-20" required minLength={5} maxLength={2000}
              value={value.proposed_action ?? ""} onChange={(e) => set({ proposed_action: e.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <label htmlFor="edit-risk" className="text-sm font-medium">Risk level</label>
              <select id="edit-risk" className="input" value={value.risk_level ?? "medium"} onChange={(e) => set({ risk_level: e.target.value })}>
                {RISK_LEVELS.map((r) => <option key={r} value={r}>{r[0].toUpperCase() + r.slice(1)}</option>)}
              </select>
            </div>
            <div className="space-y-1">
              <label htmlFor="edit-confidence" className="text-sm font-medium">Confidence (%)</label>
              <input id="edit-confidence" type="number" min={0} max={100} step={1} className="input"
                value={Math.round((value.confidence ?? 0) * 100)} onChange={(e) => set({ confidence: Number(e.target.value) / 100 })} />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => { setDraft({}); onCancel(); }}>Cancel</button>
            <button type="submit" className="btn-primary">Save changes</button>
          </div>
        </form>
      )}
    </dialog>
  );
}
