# ADR 0008: Customer 360 analytics and verifiable compliance exports

## Status

Accepted.

## Context

Risk analysts had to open tickets one by one to understand a customer's position, and there was no portfolio view by IFRS 9 stage, segment or region. Auditors could browse and verify the hash-chained audit trail, but could not take a copy away that a third party could check. Compliance reviewers needed a printable record of a ticket with its reports, execution decisions and audit entries.

## Decision

1. **Customer read models.** `GET /api/v1/customers` returns a paginated list with search (name or customer ID, LIKE wildcards escaped), segment, region, IFRS 9 stage (`stage` or its alias `ifrs9_stage`) and minimum exposure filters, each row enriched with open and total ticket counts and collateral coverage. The response includes portfolio totals for the filtered set. `GET /api/v1/customers/analytics/summary` groups count, exposure, collateral, coverage, average DPD and open tickets by stage, segment and region. `GET /api/v1/customers/{id}` returns the Customer 360 dossier. Any authenticated user may read these; linked tickets, reports and actions are limited to what the caller may see under the existing ticket visibility rules.
2. **Days past due** is not stored on the customer record. It is derived from the most recent ticket input of that customer that mentions DPD, the same text the analysis agents read.
3. **Audit export.** `GET /api/v1/audit/export?format=json|csv` (admin, auditor) returns at most 10,000 entries. The JSON bundle contains the export metadata, the result of verifying the whole chain, and `bundle_sha256`, the SHA-256 of the canonical JSON (sorted keys, no whitespace) of `entries`. The CSV export prefixes every cell that starts with `=`, `+`, `-`, `@`, tab, CR or LF (also after leading spaces) with a single quote to neutralise spreadsheet formula injection.
4. **Ticket dossier export.** `GET /api/v1/tickets/{id}/export?format=json|html` follows ticket visibility. The JSON dossier has a `dossier_sha256` over its content, excluding generation time and generator. The HTML dossier is self-contained (inline CSS, print stylesheet, no scripts or external resources), escapes every dynamic value with `html.escape`, and is served with `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`.
5. Every export is written to the audit chain as `audit.exported` or `ticket.exported` with the format and, for audit exports, the entry count.

## Consequences

- A recipient can recompute the bundle or dossier hash and compare it with the chain verification result recorded at export time.
- Because each export adds an audit entry, a later export of the same ticket contains the earlier export events; the dossier hash therefore reflects the dossier at the time it was generated.
- Exports are bounded, so a large audit table cannot exhaust memory.
- Derived DPD is only as complete as the submitted event texts; customers without a DPD mention show no value.
