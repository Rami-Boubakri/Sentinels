"use client";

import { useEffect, useRef, useState } from "react";
import { humanize } from "@/lib/format";
import type { Report, ReportContent } from "@/lib/types";

const RISK_LEVELS = ["low", "medium", "high", "critical"];

/** Every ActionType value accepted by the backend report schema. */
export const ACTION_TYPES = [
  "reclassify_stage",
  "update_provisioning",
  "adjust_credit_limit",
  "restructuring_offer",
  "update_collateral",
  "flag_anomaly",
  "field_visit",
  "recovery_procedure",
  "regulatory_report",
  "monitor",
  "no_action",
] as const;

/** Mirrors PROFILES[department].allowed_actions in the backend; the API rejects anything else with 422. */
const DEPARTMENT_ACTIONS: Record<string, readonly string[]> = {
  DIR_RISQUE: ["reclassify_stage", "update_provisioning", "monitor", "no_action"],
  DIR_GGEI: ["restructuring_offer", "adjust_credit_limit", "monitor", "no_action"],
  DIR_DATA: ["flag_anomaly", "monitor", "no_action"],
  DIR_SFAX: ["field_visit", "monitor", "no_action"],
  DIR_ALM: ["update_provisioning", "regulatory_report", "monitor", "no_action"],
  DIR_GARANTIES: ["update_collateral", "monitor", "no_action"],
  DIR_RECOUVREMENT: ["recovery_procedure", "restructuring_offer", "monitor", "no_action"],
};

export type ParameterKey =
  | "target_stage"
  | "provisioning_rate"
  | "credit_limit_change_pct"
  | "moratorium_months"
  | "rate_reduction_points"
  | "collateral_coverage_target";

export interface ParameterField {
  key: ParameterKey;
  label: string;
  min: number;
  max: number;
  step: number;
  integer?: boolean;
  required?: boolean;
  hint: string;
}

/** Structured parameters read by the execution guardrails, keyed by action type, with the backend schema bounds. */
export const ACTION_PARAMETERS: Record<string, ParameterField[]> = {
  reclassify_stage: [{
    key: "target_stage", label: "Target IFRS 9 stage", min: 1, max: 3, step: 1, integer: true, required: true,
    hint: "Whole number from 1 to 3. Moving to a lower stage than the customer's current stage requires credit committee approval.",
  }],
  update_provisioning: [{
    key: "provisioning_rate", label: "Provisioning rate (%)", min: 0, max: 100, step: 0.1, required: true,
    hint: "Percentage of exposure, from 0 to 100. A change of more than 50 points requires committee approval.",
  }],
  adjust_credit_limit: [{
    key: "credit_limit_change_pct", label: "Credit limit change (%)", min: -100, max: 100, step: 0.1, required: true,
    hint: "Percentage change from -100 to 100; negative values reduce the limit. Automatic increases are not permitted.",
  }],
  restructuring_offer: [
    {
      key: "moratorium_months", label: "Moratorium (months)", min: 0, max: 36, step: 1, integer: true,
      hint: "Whole number of months from 0 to 36. More than 12 months requires committee approval.",
    },
    {
      key: "rate_reduction_points", label: "Rate reduction (points)", min: 0, max: 10, step: 0.1,
      hint: "Percentage points from 0 to 10. More than 3 points requires committee approval.",
    },
  ],
  update_collateral: [{
    key: "collateral_coverage_target", label: "Collateral coverage target (%)", min: 0, max: 300, step: 0.1, required: true,
    hint: "Percentage from 0 to 300. Execution requires a target between 80% and 150%.",
  }],
};

export const PARAMETER_LABELS: Record<ParameterKey, string> = Object.fromEntries(
  Object.values(ACTION_PARAMETERS).flat().map((f) => [f.key, f.label]),
) as Record<ParameterKey, string>;

type ParamDraft = Partial<Record<ParameterKey, string>>;

function toDraft(params: ReportContent["parameters"]): ParamDraft {
  const out: ParamDraft = {};
  for (const [k, v] of Object.entries(params ?? {})) if (v != null) out[k as ParameterKey] = String(v);
  return out;
}

function validateParam(field: ParameterField, raw: string | undefined): string | null {
  const text = (raw ?? "").trim();
  if (!text) return field.required ? `${field.label} is required for this action type.` : null;
  const n = Number(text);
  if (!Number.isFinite(n)) return `${field.label} must be a number.`;
  if (field.integer && !Number.isInteger(n)) return `${field.label} must be a whole number.`;
  if (n < field.min || n > field.max) return `${field.label} must be between ${field.min} and ${field.max}.`;
  return null;
}

/** Lets a reviewer correct an agent report before approving it. The backend re-validates the full schema. */
export function EditReportDialog({ report, onSave, onCancel }: {
  report: Report | null; onSave: (content: ReportContent) => void; onCancel: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState<ReportContent>({});
  const [actionType, setActionType] = useState<string | null>(null);
  const [params, setParams] = useState<ParamDraft | null>(null);
  const [confidencePct, setConfidencePct] = useState<string | null>(null);
  const [errors, setErrors] = useState<Partial<Record<ParameterKey | "confidence" | "analysis" | "proposed_action", string>>>({});

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (report && !d.open) d.showModal();
    if (!report && d.open) d.close();
  }, [report]);

  const reset = () => { setDraft({}); setActionType(null); setParams(null); setConfidencePct(null); setErrors({}); };
  const value = { ...report?.content, ...draft };
  const set = (patch: ReportContent) => setDraft((prev) => ({ ...prev, ...patch }));

  const currentType = actionType ?? report?.content.action_type ?? "monitor";
  const currentParams = params ?? toDraft(report?.content.parameters);
  const currentConfidence = confidencePct ?? String(Math.round((report?.content.confidence ?? report?.confidence ?? 0) * 100));
  const fields = ACTION_PARAMETERS[currentType] ?? [];
  const allowed = report ? DEPARTMENT_ACTIONS[report.department_id] : undefined;
  const outsideMandate = (a: string) => !!allowed && !allowed.includes(a) && a !== report?.content.action_type;

  const submit = () => {
    const next: typeof errors = {};
    const analysis = (value.analysis ?? "").trim();
    const proposed = (value.proposed_action ?? "").trim();
    if (analysis.length < 20) next.analysis = "Analysis must be at least 20 characters.";
    if (proposed.length < 5) next.proposed_action = "Proposed action must be at least 5 characters.";
    for (const f of fields) {
      const err = validateParam(f, currentParams[f.key]);
      if (err) next[f.key] = err;
    }
    const conf = Number(currentConfidence);
    if (!currentConfidence.trim() || !Number.isFinite(conf) || conf < 0 || conf > 100) {
      next.confidence = "Confidence (%) must be between 0 and 100.";
    }
    setErrors(next);
    if (Object.keys(next).length > 0) {
      const first = Object.keys(next)[0];
      const id = first === "analysis" ? "edit-analysis" : first === "proposed_action" ? "edit-action" : `edit-${first}`;
      ref.current?.querySelector<HTMLElement>(`#${id}`)?.focus();
      return;
    }
    // Only the parameters that belong to the selected action type are kept.
    const parameters: Record<string, number | null> = {};
    for (const f of fields) {
      const text = (currentParams[f.key] ?? "").trim();
      parameters[f.key] = text ? Number(text) : null;
    }
    onSave({
      ...value,
      action_type: currentType,
      parameters,
      confidence: Math.round(conf * 100) / 10000,
    });
    reset();
  };

  return (
    <dialog ref={ref} onCancel={() => { reset(); onCancel(); }} aria-labelledby="edit-title"
      className="m-auto max-h-[calc(100vh-2rem)] w-[40rem] max-w-[calc(100vw-2rem)] overflow-y-auto rounded-xl border border-border bg-card p-0 text-foreground shadow-2xl backdrop:bg-black/50">
      {report && (
        <form noValidate className="space-y-4 p-6" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <h2 id="edit-title" className="text-lg font-semibold">Modify report</h2>
          <p className="text-sm text-muted-foreground">Your changes are versioned, marked as human edited and recorded in the audit trail.</p>
          <div className="space-y-1">
            <label htmlFor="edit-analysis" className="text-sm font-medium">Analysis</label>
            <textarea id="edit-analysis" className="input h-28" required maxLength={2000}
              aria-invalid={errors.analysis ? true : undefined} aria-describedby={errors.analysis ? "edit-analysis-error" : undefined}
              value={value.analysis ?? ""} onChange={(e) => set({ analysis: e.target.value })} />
            {errors.analysis && <p id="edit-analysis-error" role="alert" className="text-xs text-danger">{errors.analysis}</p>}
          </div>
          <div className="space-y-1">
            <label htmlFor="edit-action-type" className="text-sm font-medium">Action type</label>
            <select id="edit-action-type" className="input" value={currentType} aria-describedby="edit-action-type-hint"
              onChange={(e) => { setActionType(e.target.value); setErrors({}); }}>
              {ACTION_TYPES.map((a) => (
                <option key={a} value={a} disabled={outsideMandate(a)}>
                  {humanize(a)}{outsideMandate(a) ? " (outside department mandate)" : ""}
                </option>
              ))}
            </select>
            <p id="edit-action-type-hint" className="text-xs text-muted-foreground">Action types outside this department&apos;s mandate are disabled.</p>
          </div>
          <div className="space-y-1">
            <label htmlFor="edit-action" className="text-sm font-medium">Proposed action</label>
            <textarea id="edit-action" className="input h-20" required maxLength={600}
              aria-invalid={errors.proposed_action ? true : undefined} aria-describedby={errors.proposed_action ? "edit-action-error" : undefined}
              value={value.proposed_action ?? ""} onChange={(e) => set({ proposed_action: e.target.value })} />
            {errors.proposed_action && <p id="edit-action-error" role="alert" className="text-xs text-danger">{errors.proposed_action}</p>}
          </div>
          <fieldset className="rounded-md border border-border p-3">
            <legend className="px-1 text-sm font-semibold">Action parameters</legend>
            {fields.length === 0 ? (
              <p className="text-sm text-muted-foreground">{humanize(currentType)} has no structured parameters.</p>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2">
                {fields.map((f) => {
                  const err = errors[f.key];
                  return (
                    <div key={f.key} className="space-y-1">
                      <label htmlFor={`edit-${f.key}`} className="text-sm font-medium">
                        {f.label}{f.required && <span aria-hidden="true"> *</span>}
                        {f.required && <span className="sr-only"> (required)</span>}
                      </label>
                      <input id={`edit-${f.key}`} name={f.key} type="number" inputMode={f.integer ? "numeric" : "decimal"}
                        min={f.min} max={f.max} step={f.step} required={f.required} className="input"
                        aria-describedby={`edit-${f.key}-hint${err ? ` edit-${f.key}-error` : ""}`} aria-invalid={err ? true : undefined}
                        value={currentParams[f.key] ?? ""}
                        onChange={(e) => { const v = e.target.value; setParams({ ...currentParams, [f.key]: v }); }} />
                      <p id={`edit-${f.key}-hint`} className="text-xs text-muted-foreground">{f.hint}</p>
                      {err && <p id={`edit-${f.key}-error`} role="alert" className="text-xs text-danger">{err}</p>}
                    </div>
                  );
                })}
              </div>
            )}
          </fieldset>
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
                aria-describedby={`edit-confidence-hint${errors.confidence ? " edit-confidence-error" : ""}`}
                aria-invalid={errors.confidence ? true : undefined}
                value={currentConfidence} onChange={(e) => setConfidencePct(e.target.value)} />
              <p id="edit-confidence-hint" className="text-xs text-muted-foreground">Percentage from 0 to 100 (for example 90 for 0.90).</p>
              {errors.confidence && <p id="edit-confidence-error" role="alert" className="text-xs text-danger">{errors.confidence}</p>}
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={() => { reset(); onCancel(); }}>Cancel</button>
            <button type="submit" className="btn-primary">Save changes</button>
          </div>
        </form>
      )}
    </dialog>
  );
}
