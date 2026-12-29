"""Verifiable compliance exports: audit bundles (JSON/CSV) and ticket dossiers (JSON/HTML).

* JSON bundles carry a SHA-256 over the canonical JSON of their entries so a recipient can
  recompute it, plus the result of verifying the full hash chain at export time.
* CSV cells are neutralised against spreadsheet formula injection.
* HTML dossiers escape every dynamic value and are served under a restrictive CSP.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from sentinels import __version__
from sentinels.agents.execution.executor import display_summary
from sentinels.core import audit
from sentinels.core.deps import Principal
from sentinels.models import AuditLog, Ticket
from sentinels.schemas.agent import normalize_report_content
from sentinels.services.customers import coverage_pct, latest_dpd
from sentinels.services.views import visible_reports

MAX_AUDIT_EXPORT_ROWS = 10_000
MAX_TICKET_AUDIT_ROWS = 1_000

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")

AUDIT_CSV_COLUMNS = (
    "id",
    "created_at",
    "event_type",
    "entity_type",
    "entity_id",
    "actor",
    "actor_role",
    "ticket_id",
    "department_id",
    "details",
    "prev_hash",
    "hash",
    "hmac",
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_of(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def csv_safe(value: Any) -> str:
    """Neutralise spreadsheet formula injection (OWASP CSV Injection guidance)."""
    if value is None:
        return ""
    text = (
        value
        if isinstance(value, str)
        else canonical_json(value)
        if isinstance(value, (dict, list))
        else str(value)
    )
    if text.startswith(_FORMULA_PREFIXES) or text.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    aware = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return aware.astimezone(UTC).isoformat()


def audit_entry(log: AuditLog) -> dict[str, Any]:
    return {
        "id": log.id,
        "created_at": _iso(log.created_at),
        "event_type": log.event_type,
        "entity_type": log.entity_type,
        "entity_id": log.entity_id,
        "actor": log.actor,
        "actor_role": log.actor_role,
        "ticket_id": log.ticket_id,
        "department_id": log.department_id,
        "details": log.details or {},
        "prev_hash": log.prev_hash,
        "hash": log.hash,
        "hmac": log.hmac,
    }


def audit_rows(
    db: Session, *, ticket_id: int | None, action: str | None, limit: int
) -> tuple[list[AuditLog], bool]:
    q = db.query(AuditLog)
    if ticket_id is not None:
        q = q.filter(AuditLog.ticket_id == ticket_id)
    if action:
        q = q.filter(AuditLog.event_type == action)
    limit = max(1, min(limit, MAX_AUDIT_EXPORT_ROWS))
    rows = q.order_by(AuditLog.id).limit(limit + 1).all()
    return rows[:limit], len(rows) > limit


def chain_verification(db: Session) -> dict[str, Any]:
    result = audit.verify_chain(db)
    return {
        "valid": result.valid,
        "checked": result.checked,
        "first_invalid_id": result.first_invalid_id,
        "reason": result.reason,
        "hmac_checked": result.hmac_checked,
        "head_hash": result.head_hash,
        "verified_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
    }


def audit_bundle(
    db: Session,
    user: Principal,
    *,
    ticket_id: int | None = None,
    action: str | None = None,
    limit: int = MAX_AUDIT_EXPORT_ROWS,
) -> dict[str, Any]:
    rows, truncated = audit_rows(db, ticket_id=ticket_id, action=action, limit=limit)
    entries = [audit_entry(r) for r in rows]
    return {
        "format": "sentinels-audit-bundle/v1",
        "application_version": __version__,
        "exported_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "exported_by": {"username": user.username, "role": str(user.role.value)},
        "filters": {"ticket_id": ticket_id, "action": action, "limit": min(limit, MAX_AUDIT_EXPORT_ROWS)},
        "chain_verification": chain_verification(db),
        "entry_count": len(entries),
        "truncated": truncated,
        "hash_algorithm": "SHA-256 over canonical JSON (sorted keys, no whitespace) of entries",
        "bundle_sha256": sha256_of(entries),
        "entries": entries,
    }


def audit_csv(rows: list[AuditLog]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(AUDIT_CSV_COLUMNS)
    for log in rows:
        entry = audit_entry(log)
        writer.writerow([csv_safe(entry[col]) for col in AUDIT_CSV_COLUMNS])
    return buf.getvalue()


def ticket_dossier(db: Session, user: Principal, ticket: Ticket) -> dict[str, Any]:
    reports = visible_reports(ticket, user)
    customer = ticket.customer
    ev = ticket.input_event
    audit_logs = (
        db.query(AuditLog)
        .filter(AuditLog.ticket_id == ticket.id)
        .order_by(AuditLog.id)
        .limit(MAX_TICKET_AUDIT_ROWS)
        .all()
    )
    if not user.sees_all_departments and user.department_id:
        audit_logs = [a for a in audit_logs if a.department_id in (None, user.department_id)]

    customer_snapshot = None
    if customer is not None:
        customer_snapshot = {
            "id": customer.id,
            "name": customer.name,
            "segment": customer.segment,
            "sector": customer.sector,
            "region": customer.region,
            "loan_size": customer.loan_size,
            "risk_stage": customer.risk_stage,
            "provisioning_rate": customer.provisioning_rate,
            "credit_limit": customer.credit_limit,
            "collateral_value": customer.collateral_value,
            "collateral_coverage_pct": coverage_pct(customer.collateral_value, customer.loan_size),
            "days_past_due": latest_dpd(db, [customer.id]).get(customer.id),
            "on_watchlist": customer.on_watchlist,
            "recovery_status": customer.recovery_status,
        }
    report_rows = []
    action_rows = []
    for r in reports:
        report_rows.append(
            {
                "id": r.id,
                "department_id": r.department_id,
                "status": r.status,
                "risk_level": r.risk_level,
                "confidence": r.confidence,
                "action_type": r.action_type,
                "content": normalize_report_content(r.content),
                "version": r.version,
                "human_edited": r.human_edited,
                "reviewed_by": r.reviewed_by,
                "created_at": _iso(r.created_at),
                "updated_at": _iso(r.updated_at),
            }
        )
        for a in r.actions:
            action_rows.append(
                {
                    "id": a.id,
                    "report_id": r.id,
                    "department_id": a.department_id,
                    "action_type": a.action_type,
                    "status": a.status,
                    "summary": display_summary(a.summary),
                    "changes": a.changes or {},
                    "guardrail_violations": a.guardrail_violations or [],
                    "approved_by": a.approved_by,
                    "created_at": _iso(a.created_at),
                }
            )
    body: dict[str, Any] = {
        "format": "sentinels-ticket-dossier/v1",
        "application_version": __version__,
        "generated_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        "generated_by": {"username": user.username, "role": str(user.role.value)},
        "ticket": {
            "id": ticket.id,
            "customer_id": ticket.customer_id,
            "event_type": ticket.event_type,
            "status": ticket.status,
            "target_departments": ticket.target_departments or [],
            "created_by": ticket.created_by,
            "created_at": _iso(ticket.created_at),
            "updated_at": _iso(ticket.updated_at),
            "source": ev.source if ev else None,
            "details": ev.details if ev else "",
            "security_findings": ev.security_findings if ev else [],
        },
        "customer": customer_snapshot,
        "reports": report_rows,
        "actions": action_rows,
        "audit_entries": [audit_entry(a) for a in audit_logs],
        "chain_verification": chain_verification(db),
    }
    # Hash covers the dossier content, excluding generation metadata that changes between exports.
    hashed = {
        k: v for k, v in body.items() if k not in {"generated_at", "generated_by", "chain_verification"}
    }
    hashed["chain_head_hash"] = body["chain_verification"]["head_hash"]
    body["hash_algorithm"] = "SHA-256 over canonical JSON of the dossier excluding generated_at/generated_by"
    body["dossier_sha256"] = sha256_of(hashed)
    return body


def _e(value: Any) -> str:
    if value is None:
        return "&mdash;"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return html.escape(str(value), quote=True)


def _human(value: Any) -> str:
    if value is None or value == "":
        return "&mdash;"
    return html.escape(str(value).replace("_", " ").capitalize(), quote=True)


#: Human-readable labels for audit event types, shared in spirit with the console audit trail.
AUDIT_EVENT_LABELS: dict[str, str] = {
    "login_succeeded": "Login succeeded",
    "login_failed": "Login failed",
    "auth.login_blocked_locked": "Login blocked (account locked)",
    "auth.account_locked": "Account locked",
    "auth.logout": "Logout",
    "auth.token_refreshed": "Token refreshed",
    "auth.refresh_reuse_detected": "Refresh token reuse detected",
    "auth.session_revoked": "Session revoked",
    "ticket_created": "Ticket created",
    "ticket.created": "Ticket created",
    "ticket.exported": "Ticket exported",
    "rate_limited": "Rate limited",
    "event_quarantined": "Event quarantined",
    "quarantine_dismissed": "Quarantine dismissed",
    "quarantine_released": "Quarantine released",
    "routing_complete": "Routing complete",
    "agent_done": "Agent analysis completed",
    "agent_failed": "Agent analysis failed",
    "agent_reanalysis_done": "Agent re-analysis completed",
    "analysis_complete": "Analysis complete",
    "pipeline_failed": "Pipeline failed",
    "report_validated": "Report validated",
    "report_rejected": "Report rejected",
    "report_retry": "Report re-analysis requested",
    "report_modified": "Report modified",
    "action_executed": "Action executed",
    "action_blocked": "Action blocked by guardrails",
    "user.created": "User created",
    "user.updated": "User updated",
    "user.unlocked": "User unlocked",
    "user.password_reset": "Password reset",
    "audit_verified": "Audit verified",
    "audit.exported": "Audit exported",
    "seed.synthetic_loaded": "Synthetic data loaded",
}


def audit_event_label(event_type: Any) -> str:
    """Readable, sentence-case label for an audit event type; unknown types are humanised."""
    if event_type is None or event_type == "":
        return ""
    key = str(event_type)
    if key in AUDIT_EVENT_LABELS:
        return AUDIT_EVENT_LABELS[key]
    words = key.replace(".", " ").replace("_", " ").split()
    text = " ".join(words)
    return text[:1].upper() + text[1:].lower() if text else key


def _reviewer(action: dict[str, Any]) -> str:
    """Who decided on an action: 'Approved by' when executed, 'Requested by' when blocked."""
    name = _e(action.get("approved_by"))
    if action.get("status") == "blocked":
        return f"Requested by {name}"
    if action.get("status") == "executed":
        return f"Approved by {name}"
    return name


def _money(value: Any) -> str:
    if value is None:
        return "&mdash;"
    return html.escape(f"TND {float(value):,.0f}")


def _pretty_time(value: str | None) -> str:
    if not value:
        return "&mdash;"
    return html.escape(value.replace("T", " ")[:19] + " UTC")


_HTML_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; background: #f3f4f6; color: #111827; font: 14px/1.5 "Segoe UI", Arial, Helvetica, sans-serif; }
main { max-width: 960px; margin: 24px auto; background: #fff; padding: 40px 48px; border: 1px solid #d1d5db; }
header.doc { border-bottom: 3px solid #1e3a8a; padding-bottom: 16px; margin-bottom: 24px; display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.brand { font-size: 12px; letter-spacing: .12em; text-transform: uppercase; color: #1e3a8a; font-weight: 700; }
h1 { font-size: 24px; margin: 4px 0; }
h2 { font-size: 16px; margin: 28px 0 8px; color: #1e3a8a; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }
.muted { color: #4b5563; font-size: 12px; }
.classification { align-self: flex-start; border: 1px solid #b91c1c; color: #b91c1c; font-weight: 700; font-size: 11px; padding: 4px 8px; letter-spacing: .08em; }
table { width: 100%; border-collapse: collapse; margin-top: 4px; }
th, td { border: 1px solid #e5e7eb; padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: #f3f4f6; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: #374151; }
dl.grid { display: grid; grid-template-columns: 200px 1fr 200px 1fr; gap: 4px 12px; margin: 0; }
dl.grid dt { color: #4b5563; }
dl.grid dd { margin: 0; font-weight: 600; }
.narrative { white-space: pre-wrap; background: #f9fafb; border: 1px solid #e5e7eb; padding: 12px; }
code { font-family: Consolas, "Courier New", monospace; font-size: 12px; word-break: break-all; }
.integrity { border: 1px solid #1e3a8a; padding: 12px; margin-top: 8px; }
footer { margin-top: 32px; border-top: 1px solid #e5e7eb; padding-top: 8px; }
@media print {
  body { background: #fff; }
  main { margin: 0; border: 0; max-width: none; padding: 0; }
  h2, table, .integrity { break-inside: avoid; page-break-inside: avoid; }
  thead { display: table-header-group; }
  @page { size: A4; margin: 18mm; }
}
@media (max-width: 640px) { main { padding: 20px; margin: 0; } dl.grid { grid-template-columns: 1fr 1fr; } }
"""


def dossier_html(d: dict[str, Any]) -> str:
    t = d["ticket"]
    c = d["customer"] or {}
    chain = d["chain_verification"]
    ref = f"TKT-{int(t['id']):04d}"
    parts: list[str] = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="referrer" content="no-referrer">',
        f"<title>Compliance dossier {_e(ref)}</title>",
        f"<style>{_HTML_STYLE}</style></head><body><main>",
        '<header class="doc"><div>',
        '<div class="brand">Sentinels &middot; NPL Risk Orchestration</div>',
        f"<h1>Ticket compliance dossier {_e(ref)}</h1>",
        f'<div class="muted">Generated {_pretty_time(d["generated_at"])} by {_e(d["generated_by"]["username"])} '
        f"({_e(d['generated_by']['role'])})</div></div>",
        '<div class="classification">CONFIDENTIAL &middot; INTERNAL USE</div></header>',
        "<h2>Ticket</h2>",
        '<dl class="grid">',
        f"<dt>Event type</dt><dd>{_human(t['event_type'])}</dd>",
        f"<dt>Status</dt><dd>{_human(t['status'])}</dd>",
        f"<dt>Submitted by</dt><dd>{_e(t['created_by'])}</dd>",
        f"<dt>Submitted at</dt><dd>{_pretty_time(t['created_at'])}</dd>",
        f"<dt>Source</dt><dd>{_e(t['source'])}</dd>",
        f"<dt>Routed departments</dt><dd>{_e(', '.join(t['target_departments']))}</dd>",
        "</dl>",
        f'<p class="narrative">{_e(t["details"])}</p>',
        "<h2>Customer snapshot</h2>",
    ]
    if c:
        cov = c.get("collateral_coverage_pct")
        parts += [
            '<dl class="grid">',
            f"<dt>Customer</dt><dd>{_e(c.get('name'))} ({_e(c.get('id'))})</dd>",
            f"<dt>Segment / sector</dt><dd>{_e(c.get('segment'))} / {_e(c.get('sector'))}</dd>",
            f"<dt>Region</dt><dd>{_e(c.get('region'))}</dd>",
            f"<dt>Outstanding exposure</dt><dd>{_money(c.get('loan_size'))}</dd>",
            f"<dt>IFRS 9 stage</dt><dd>Stage {_e(c.get('risk_stage'))}</dd>",
            f"<dt>Provisioning rate</dt><dd>{_e(c.get('provisioning_rate'))}%</dd>",
            f"<dt>Collateral value</dt><dd>{_money(c.get('collateral_value'))}</dd>",
            f"<dt>Collateral coverage</dt><dd>{_e(cov) + '%' if cov is not None else '&mdash;'}</dd>",
            f"<dt>Days past due</dt><dd>{_e(c.get('days_past_due'))}</dd>",
            f"<dt>Watchlist</dt><dd>{_e(c.get('on_watchlist'))}</dd>",
            "</dl>",
        ]
    else:
        parts.append('<p class="muted">No customer record linked.</p>')

    parts.append("<h2>Department reports</h2>")
    if d["reports"]:
        parts.append(
            "<table><thead><tr><th>Department</th><th>Status</th><th>Risk</th><th>Proposed action</th>"
            "<th>Version</th><th>Reviewed by</th><th>Updated</th></tr></thead><tbody>"
        )
        for r in d["reports"]:
            analysis = (r.get("content") or {}).get("analysis")
            parts.append(
                f"<tr><td>{_e(r['department_id'])}</td><td>{_human(r['status'])}</td>"
                f"<td>{_human(r['risk_level'])}</td><td>{_human(r['action_type'])}"
                + (f'<div class="muted">{_e(analysis)}</div>' if analysis else "")
                + f"</td><td>v{_e(r['version'])}{' (edited)' if r['human_edited'] else ''}</td>"
                f"<td>{_e(r['reviewed_by'])}</td><td>{_pretty_time(r['updated_at'])}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No department reports visible.</p>')

    parts.append("<h2>Execution actions</h2>")
    if d["actions"]:
        parts.append(
            "<table><thead><tr><th>Department</th><th>Action</th><th>Outcome</th><th>Summary</th>"
            "<th>Reviewed by</th><th>Time</th></tr></thead><tbody>"
        )
        for a in d["actions"]:
            violations = a.get("guardrail_violations") or []
            parts.append(
                f"<tr><td>{_e(a['department_id'])}</td><td>{_human(a['action_type'])}</td>"
                f"<td>{_human(a['status'])}</td><td>{_e(a['summary'])}"
                + ("<ul>" + "".join(f"<li>{_e(v)}</li>" for v in violations) + "</ul>" if violations else "")
                + f"</td><td>{_reviewer(a)}</td><td>{_pretty_time(a['created_at'])}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No execution actions recorded.</p>')

    parts.append("<h2>Audit trail for this ticket</h2>")
    if d["audit_entries"]:
        parts.append(
            "<table><thead><tr><th>#</th><th>Time</th><th>Event</th><th>Actor</th><th>Entry hash</th></tr></thead><tbody>"
        )
        for a in d["audit_entries"]:
            parts.append(
                f"<tr><td>{_e(a['id'])}</td><td>{_pretty_time(a['created_at'])}</td><td>{_e(audit_event_label(a['event_type']))}</td>"
                f"<td>{_e(a['actor'])} ({_e(a['actor_role'])})</td><td><code>{_e(a['hash'])}</code></td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append('<p class="muted">No audit entries linked to this ticket.</p>')

    parts += [
        "<h2>Integrity</h2>",
        '<div class="integrity">',
        f"<div>Dossier SHA-256: <code>{_e(d['dossier_sha256'])}</code></div>",
        f"<div>Audit chain verification: <strong>{'VALID' if chain['valid'] else 'INVALID'}</strong> "
        f"({_e(chain['checked'])} entries checked{', HMAC signatures verified' if chain['hmac_checked'] else ''})</div>",
        f"<div>Chain head hash: <code>{_e(chain['head_hash'])}</code></div>",
        "</div>",
        f'<footer class="muted">Sentinels {_e(d["application_version"])} &middot; This document contains confidential '
        "banking information. Verify the dossier hash against the JSON export before relying on it.</footer>",
        "</main></body></html>",
    ]
    return "".join(parts)
