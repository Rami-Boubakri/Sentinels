export type Role = "admin" | "operator" | "department_worker" | "auditor";

export interface User {
  username: string;
  full_name: string;
  role: Role;
  department_id: string | null;
}

export interface Action {
  id: number;
  action_type: string;
  status: "executed" | "blocked";
  summary: string;
  changes: Record<string, unknown>;
  guardrail_violations: string[];
  approved_by: string;
  created_at: string;
}

export interface ReportContent {
  analysis?: string;
  proposed_action?: string;
  action_type?: string;
  parameters?: Record<string, number | null>;
  confidence?: number;
  risk_level?: string;
  key_factors?: string[];
}

export interface Report {
  id: number;
  ticket_id: number;
  department_id: string;
  status: string;
  content: ReportContent;
  risk_level: string | null;
  confidence: number | null;
  action_type: string | null;
  llm_provider: string;
  llm_error: string | null;
  human_edited: boolean;
  version: number;
  reviewed_by: string | null;
  created_at: string;
  updated_at: string;
  actions: Action[];
}

export interface TicketSummary {
  id: number;
  customer_id: string;
  customer_name: string;
  event_type: string;
  status: string;
  created_by: string;
  created_at: string;
  target_departments: string[];
  report_count: number;
  reviewed_count: number;
  highest_risk: string | null;
}

export interface Customer {
  id: string;
  name: string;
  segment: string;
  sector: string;
  region: string;
  loan_size: number;
  risk_stage: number;
  provisioning_rate: number;
  on_watchlist: boolean;
  recovery_status: string;
}

export interface TicketDetail extends TicketSummary {
  details: string;
  metadata: Record<string, unknown>;
  customer: Customer | null;
  reports: Report[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  event_type: string;
  entity_type: string;
  entity_id: string;
  actor: string;
  actor_role: string;
  ticket_id: number | null;
  department_id: string | null;
  details: Record<string, unknown>;
  hash: string;
  prev_hash: string;
  hmac: string | null;
}

export interface VerifyResult {
  valid: boolean;
  checked: number;
  first_invalid_id: number | null;
  reason: string | null;
  hmac_checked: boolean;
  head_hash: string | null;
}

export interface QuarantineItem {
  id: number;
  submitted_by: string;
  customer_id: string;
  event_type: string;
  payload: { details?: string };
  score: number;
  findings: { signature: string; tier_name: string; field: string; view: string }[];
  status: string;
  reviewed_by: string | null;
  released_ticket_id: number | null;
  created_at: string;
}

export interface DecodedArtifact {
  field: string;
  technique: string;
  view: string;
  detail: string;
  decoded: string;
}

export interface LayerDetail {
  field?: string;
  signature?: string;
  tier_name?: string;
  view?: string;
  excerpt?: string;
  rule?: string;
  weight?: number;
  detail?: string;
  technique?: string;
}

export interface LayerBreakdown {
  layer: number;
  name: string;
  score: number;
  triggered: boolean;
  matched_rules: string[];
  details: LayerDetail[];
}

export interface PayloadAnalysis {
  verdict: "allow" | "block";
  risk_score: number;
  threshold: number;
  heuristic_threshold: number;
  latency_ms: number;
  layers: LayerBreakdown[];
  matched_rules: string[];
  decoded_artifacts: DecodedArtifact[];
  blocked_by: string[];
  fields_scanned: number;
}

export interface EngineInfo {
  engine_version: string;
  layers: { layer: number; name: string; description: string; techniques: string[] }[];
  signature_count: number;
  signature_tiers: Record<string, string>;
  signature_threshold: number;
  heuristic_threshold: number;
  supported_deobfuscators: string[];
  classifier_enabled: boolean;
  benchmark: Record<string, { samples: number; precision: number; recall: number; fpr: number; f1: number; p95_latency_ms: number }>;
}
