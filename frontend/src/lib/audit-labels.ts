/** Human-readable labels for every audit event type the backend records. */
export const AUDIT_EVENT_LABELS: Record<string, string> = {
  login_succeeded: "Login succeeded",
  login_failed: "Login failed",
  "auth.login_blocked_locked": "Login blocked (account locked)",
  "auth.account_locked": "Account locked",
  "auth.logout": "Logout",
  "auth.token_refreshed": "Token refreshed",
  "auth.refresh_reuse_detected": "Refresh token reuse detected",
  "auth.session_revoked": "Session revoked",
  ticket_created: "Ticket created",
  "ticket.created": "Ticket created",
  "ticket.exported": "Ticket exported",
  rate_limited: "Rate limited",
  event_quarantined: "Event quarantined",
  quarantine_dismissed: "Quarantine dismissed",
  quarantine_released: "Quarantine released",
  routing_complete: "Routing complete",
  agent_done: "Agent analysis completed",
  agent_failed: "Agent analysis failed",
  agent_reanalysis_done: "Agent re-analysis completed",
  analysis_complete: "Analysis complete",
  pipeline_failed: "Pipeline failed",
  report_validated: "Report validated",
  report_rejected: "Report rejected",
  report_retry: "Report re-analysis requested",
  report_modified: "Report modified",
  action_executed: "Action executed",
  action_blocked: "Action blocked by guardrails",
  "user.created": "User created",
  "user.updated": "User updated",
  "user.unlocked": "User unlocked",
  "user.password_reset": "Password reset",
  audit_verified: "Audit verified",
  "audit.exported": "Audit exported",
  "seed.synthetic_loaded": "Synthetic data loaded",
};

/**
 * Readable, sentence-case label for an audit event type.
 * Unknown types fall back to a humanised form with namespace prefixes flattened
 * (for example "auth.password_changed" becomes "Auth password changed").
 */
export function auditEventLabel(eventType: string | null | undefined): string {
  if (!eventType) return "—";
  const known = AUDIT_EVENT_LABELS[eventType];
  if (known) return known;
  const text = eventType.replace(/[._]+/g, " ").trim().toLowerCase();
  return text ? text[0].toUpperCase() + text.slice(1) : "—";
}

/** Legacy summary stored by earlier releases when the guardrails blocked an action. */
const LEGACY_BLOCKED_SUMMARY = "Blocked by execution guardrails";

/** Summary text for display; maps the legacy guardrail-block wording to the current one. */
export function actionSummary(summary: string): string {
  return summary === LEGACY_BLOCKED_SUMMARY ? "Blocked by guardrails" : summary;
}

/** Who decided on an execution action: executed actions were approved, blocked ones only requested. */
export function reviewerLabel(status: string): string {
  if (status === "blocked") return "Requested by";
  if (status === "executed") return "Approved by";
  return "Reviewed by";
}
