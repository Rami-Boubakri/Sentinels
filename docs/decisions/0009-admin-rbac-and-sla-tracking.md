# ADR 0009: Admin user management and ticket SLA tracking

## Status

Accepted.

## Context

Demo and production accounts were managed only through the seed script and the database. Locked accounts (after repeated failed logins) needed manual SQL to unlock, and there was no supported way to disable a user or reset a password. Separately, tickets had no resolution deadline, so reviewers could not see which cases were close to or past their expected handling time.

## Decision

1. **Admin-only user management.** `GET /api/v1/users`, `POST /api/v1/users` and `PATCH /api/v1/users/{user_id}` require the admin role. Responses never include password hashes. New passwords and resets must be at least 12 characters and contain upper case, lower case, a digit and a symbol; passwords are stored with argon2.
2. **Lockout protection for administrators.** An admin cannot deactivate or demote their own account, and no change may leave zero active admins; both return 409.
3. **Unlock and password reset.** `unlock: true` clears `failed_login_attempts` and `locked_until`. A password reset revokes all of that user's refresh tokens, so existing sessions cannot be renewed.
4. **Audit.** `user.created`, `user.updated`, `user.unlocked` and `user.password_reset` are appended to the audit chain.
5. **SLA deadline stored, status derived.** Migration `0003_ticket_sla` adds a nullable `sla_due_at`, backfilled from `created_at` plus the window for the event type (4 h for default, suspicious_transaction and fraud; 24 h for early_warning, rating_downgrade and missed_installment; 48 h otherwise). Intake sets the deadline for new tickets. `sla_status` and `sla_remaining_minutes` are computed on read, so they never go stale: `met` (closed on time), `breached` (deadline passed before closure), `at_risk` (open, at most 25% of the window left), `on_track` otherwise.
6. **Filtering.** `GET /api/v1/tickets?sla_status=...` applies the same rules in SQL, and the unified dashboard returns SLA counts. The console shows SLA badges on the dashboard, ticket list and ticket detail, and an SLA filter on the ticket list.
7. **Console.** `/admin/users` is linked from the navigation for admins only; the API enforces the role regardless of the UI.

## Consequences

- Account recovery no longer needs database access, and every administrative change is auditable.
- SLA status changes with time without background jobs, at the cost of computing it on each read.
- Rows created before the migration without `sla_due_at` fall back to the deterministic deadline computed from `created_at`.
- Closing time is approximated by the ticket's `updated_at` when it is closed.
