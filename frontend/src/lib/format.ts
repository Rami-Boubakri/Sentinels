export const DEPARTMENTS: Record<string, string> = {
  DIR_RISQUE: "Risk Surveillance",
  DIR_GGEI: "Corporate Credit (GGEI)",
  DIR_DATA: "Data Analytics",
  DIR_SFAX: "Sfax Regional Office",
  DIR_ALM: "Management Control & ALM",
  DIR_GARANTIES: "Collateral Monitoring",
  DIR_RECOUVREMENT: "Amicable Recovery",
};

export const EVENT_TYPES: Record<string, string> = {
  early_warning: "Early warning signal",
  loan_application: "Loan application",
  loan_restructuring: "Loan restructuring",
  voluntary_restructuring: "Voluntary restructuring",
  credit_review: "Credit review",
  npl_alert: "NPL alert",
  default: "Default",
  regulatory_inquiry: "Regulatory inquiry",
  customer_complaint: "Customer complaint",
  provisioning_update: "Provisioning update",
  collection_action: "Collection action",
  audit_request: "Audit request",
};

export const ROLE_LABELS: Record<string, string> = {
  admin: "Administrator",
  operator: "Operator",
  department_worker: "Department analyst",
  auditor: "Auditor",
};

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

export function formatDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
}

export function formatTnd(value: number): string {
  return new Intl.NumberFormat("en-GB", { style: "currency", currency: "TND", notation: "compact", maximumFractionDigits: 1 }).format(value);
}

export function percent(value: number | null | undefined): string {
  return value == null ? "—" : `${Math.round(value * 100)}%`;
}

export function ticketRef(id: number): string {
  return `TKT-${String(id).padStart(4, "0")}`;
}
