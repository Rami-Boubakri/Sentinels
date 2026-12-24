"use client";

import { useEffect, useRef, useState } from "react";
import { KeyRound, LockOpen, Pencil, Plus, UserX, UserCheck } from "lucide-react";
import { api } from "@/lib/api";
import { useAsync } from "@/features/use-async";
import { useAuth } from "@/features/auth/auth-provider";
import { PageHeader } from "@/components/ui/stat";
import { EmptyState, ErrorState, Skeleton, useToast } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { DEPARTMENTS, ROLE_LABELS, formatDate } from "@/lib/format";
import type { AdminUser, Role } from "@/lib/types";

const ROLES: Role[] = ["admin", "operator", "department_worker", "auditor"];
const POLICY = "At least 12 characters, with an uppercase letter, a lowercase letter, a digit and a symbol.";

function passwordProblems(pw: string): string[] {
  const p: string[] = [];
  if (pw.length < 12) p.push("at least 12 characters");
  if (!/[A-Z]/.test(pw)) p.push("an uppercase letter");
  if (!/[a-z]/.test(pw)) p.push("a lowercase letter");
  if (!/\d/.test(pw)) p.push("a digit");
  if (!/[^A-Za-z0-9]/.test(pw)) p.push("a symbol");
  return p;
}

function StatusBadge({ user }: { user: AdminUser }) {
  if (!user.is_active) return <Badge tone="neutral">Disabled</Badge>;
  if (user.is_locked) return <Badge tone="danger">Locked</Badge>;
  return <Badge tone="success">Active</Badge>;
}

type Dialog =
  | { kind: "create" }
  | { kind: "reset"; user: AdminUser }
  | { kind: "role"; user: AdminUser }
  | null;

function Modal({ open, title, description, onClose, children }: {
  open: boolean; title: string; description?: string; onClose: () => void; children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  const id = "dlg-" + title.toLowerCase().replace(/[^a-z]+/g, "-");
  return (
    <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onClose(); }} aria-labelledby={id}
      className="m-auto w-[30rem] max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-card p-0 text-foreground shadow-2xl backdrop:bg-black/50">
      {open && (
        <div className="space-y-4 p-6">
          <h2 id={id} className="text-lg font-semibold">{title}</h2>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
          {children}
        </div>
      )}
    </dialog>
  );
}

export default function AdminUsersPage() {
  const { session } = useAuth();
  const toast = useToast();
  const isAdmin = session?.user.role === "admin";
  const { data, error, loading, reload } = useAsync(() => (isAdmin ? api.users() : Promise.resolve([] as AdminUser[])), [isAdmin]);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");

  // create form
  const [cUsername, setCUsername] = useState("");
  const [cFullName, setCFullName] = useState("");
  const [cRole, setCRole] = useState<Role>("operator");
  const [cDept, setCDept] = useState("DIR_RISQUE");
  const [cPassword, setCPassword] = useState("");
  // reset / role forms
  const [newPassword, setNewPassword] = useState("");
  const [eRole, setERole] = useState<Role>("operator");
  const [eDept, setEDept] = useState("DIR_RISQUE");

  const close = () => { setDialog(null); setFormError(null); setCPassword(""); setNewPassword(""); };

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setFormError(null);
    try {
      await fn();
      toast("success", ok);
      close();
      reload();
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Request failed";
      if (dialog) setFormError(msg);
      else toast("error", msg);
    } finally {
      setBusy(false);
    }
  };

  if (session && !isAdmin) {
    return <ErrorState message="User management is restricted to administrators." />;
  }

  const rows = (data ?? []).filter((u) => {
    const q = query.trim().toLowerCase();
    return !q || u.username.includes(q) || u.full_name.toLowerCase().includes(q);
  });
  const me = session?.user.username;

  const openRole = (u: AdminUser) => {
    setERole(u.role);
    setEDept(u.department ?? "DIR_RISQUE");
    setFormError(null);
    setDialog({ kind: "role", user: u });
  };

  return (
    <>
      <PageHeader
        title="User management"
        description="Create accounts, assign roles and departments, unlock locked accounts and reset passwords."
        actions={
          <button className="btn-primary" onClick={() => { setFormError(null); setDialog({ kind: "create" }); }}>
            <Plus className="h-4 w-4" aria-hidden="true" /> Create user
          </button>
        }
      />
      <div className="mb-4" role="search">
        <label htmlFor="user-q" className="mb-1 block text-xs font-medium text-muted-foreground">Search users</label>
        <input id="user-q" className="input w-full sm:w-64" placeholder="Username or name" value={query} onChange={(e) => setQuery(e.target.value)} />
      </div>
      {error && <ErrorState message={error} onRetry={reload} />}
      {loading && !data && <Skeleton className="h-64" />}
      {data && rows.length === 0 && <EmptyState title="No users found">Adjust the search or create a user.</EmptyState>}
      {data && rows.length > 0 && (
        <div className="card relative overflow-x-auto">
          <table className="table-base">
            <caption className="sr-only">User accounts, their roles, status and active sessions</caption>
            <thead>
              <tr>
                <th scope="col">User</th>
                <th scope="col">Role</th>
                <th scope="col" className="hidden lg:table-cell">Department</th>
                <th scope="col">Status</th>
                <th scope="col" className="hidden text-right md:table-cell">Sessions</th>
                <th scope="col" className="hidden xl:table-cell">Created</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.id}>
                  <td>
                    <div className="font-medium">{u.username}{u.username === me && <span className="ml-1 text-xs text-muted-foreground">(you)</span>}</div>
                    <div className="text-xs text-muted-foreground">{u.full_name}</div>
                    <div className="text-xs text-muted-foreground lg:hidden">{u.department ? DEPARTMENTS[u.department] ?? u.department : ""}</div>
                  </td>
                  <td><Badge tone={u.role === "admin" ? "info" : "neutral"}>{ROLE_LABELS[u.role] ?? u.role}</Badge></td>
                  <td className="hidden lg:table-cell">{u.department ? DEPARTMENTS[u.department] ?? u.department : <span className="text-muted-foreground">—</span>}</td>
                  <td>
                    <StatusBadge user={u} />
                    {u.is_locked && u.locked_until && <div className="mt-1 text-xs text-muted-foreground">until {formatDate(u.locked_until)}</div>}
                  </td>
                  <td className="hidden text-right tabular-nums md:table-cell">{u.active_sessions}</td>
                  <td className="hidden whitespace-nowrap text-muted-foreground xl:table-cell">{formatDate(u.created_at)}</td>
                  <td>
                    <div className="flex flex-wrap gap-1.5" role="group" aria-label={"Actions for " + u.username}>
                      {u.is_locked && (
                        <button className="btn-secondary px-2 py-1 text-xs" aria-label={"Unlock " + u.username} onClick={() => run(() => api.updateUser(u.id, { unlock: true }), u.username + " unlocked.")}>
                          <LockOpen className="h-3.5 w-3.5" aria-hidden="true" /> <span aria-hidden="true">Unlock</span>
                        </button>
                      )}
                      {u.username !== me && (
                        <button className="btn-secondary px-2 py-1 text-xs"
                          aria-label={(u.is_active ? "Disable " : "Enable ") + u.username} onClick={() => run(() => api.updateUser(u.id, { is_active: !u.is_active }), u.username + (u.is_active ? " disabled." : " enabled."))}>
                          {u.is_active ? <UserX className="h-3.5 w-3.5" aria-hidden="true" /> : <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />}
                          <span aria-hidden="true">{u.is_active ? "Disable" : "Enable"}</span>
                        </button>
                      )}
                      <button className="btn-secondary px-2 py-1 text-xs" aria-label={"Reset password for " + u.username} onClick={() => { setFormError(null); setDialog({ kind: "reset", user: u }); }}>
                        <KeyRound className="h-3.5 w-3.5" aria-hidden="true" /> <span aria-hidden="true">Reset password</span>
                      </button>
                      <button className="btn-secondary px-2 py-1 text-xs" aria-label={"Edit role of " + u.username} onClick={() => openRole(u)}>
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" /> <span aria-hidden="true">Edit role</span>
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal open={dialog?.kind === "create"} title="Create user" description="The new account can sign in immediately with the password you set." onClose={close}>
        <form className="space-y-3" onSubmit={(e) => {
          e.preventDefault();
          const problems = passwordProblems(cPassword);
          if (problems.length) { setFormError("Password must contain " + problems.join(", ") + "."); return; }
          void run(async () => {
            await api.createUser({ username: cUsername, password: cPassword, role: cRole, department: cRole === "department_worker" ? cDept : null, full_name: cFullName });
            setCUsername(""); setCFullName("");
          }, "User created.");
        }}>
          <div className="space-y-1">
            <label htmlFor="cu-username" className="text-sm font-medium">Username</label>
            <input id="cu-username" className="input" value={cUsername} onChange={(e) => setCUsername(e.target.value)} required minLength={3} maxLength={64} autoComplete="off" pattern="[a-z0-9][a-z0-9._\-]{2,63}" />
            <p className="text-xs text-muted-foreground">Lowercase letters, digits, dot, underscore or hyphen.</p>
          </div>
          <div className="space-y-1">
            <label htmlFor="cu-fullname" className="text-sm font-medium">Full name</label>
            <input id="cu-fullname" className="input" value={cFullName} onChange={(e) => setCFullName(e.target.value)} maxLength={128} autoComplete="off" />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label htmlFor="cu-role" className="text-sm font-medium">Role</label>
              <select id="cu-role" className="input" value={cRole} onChange={(e) => setCRole(e.target.value as Role)}>
                {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
              </select>
            </div>
            {cRole === "department_worker" && (
              <div className="space-y-1">
                <label htmlFor="cu-dept" className="text-sm font-medium">Department</label>
                <select id="cu-dept" className="input" value={cDept} onChange={(e) => setCDept(e.target.value)}>
                  {Object.entries(DEPARTMENTS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              </div>
            )}
          </div>
          <div className="space-y-1">
            <label htmlFor="cu-password" className="text-sm font-medium">Initial password</label>
            <input id="cu-password" type="password" className="input" value={cPassword} onChange={(e) => setCPassword(e.target.value)} required autoComplete="new-password" aria-describedby="cu-policy" />
            <p id="cu-policy" className="text-xs text-muted-foreground">{POLICY}</p>
          </div>
          {formError && <p role="alert" className="rounded-md border border-danger/40 bg-danger/8 p-2 text-sm text-danger">{formError}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={busy}>Create user</button>
          </div>
        </form>
      </Modal>

      <Modal open={dialog?.kind === "reset"} title="Reset password"
        description={dialog?.kind === "reset" ? "Set a new password for " + dialog.user.username + ". All of their active sessions will be signed out." : undefined} onClose={close}>
        <form className="space-y-3" onSubmit={(e) => {
          e.preventDefault();
          if (dialog?.kind !== "reset") return;
          const problems = passwordProblems(newPassword);
          if (problems.length) { setFormError("Password must contain " + problems.join(", ") + "."); return; }
          const u = dialog.user;
          void run(() => api.updateUser(u.id, { new_password: newPassword }), "Password reset for " + u.username + ".");
        }}>
          <div className="space-y-1">
            <label htmlFor="rp-password" className="text-sm font-medium">New password</label>
            <input id="rp-password" type="password" className="input" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required autoComplete="new-password" aria-describedby="rp-policy" />
            <p id="rp-policy" className="text-xs text-muted-foreground">{POLICY}</p>
          </div>
          {formError && <p role="alert" className="rounded-md border border-danger/40 bg-danger/8 p-2 text-sm text-danger">{formError}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={busy}>Reset password</button>
          </div>
        </form>
      </Modal>

      <Modal open={dialog?.kind === "role"} title="Edit role"
        description={dialog?.kind === "role" ? "Change the role and department of " + dialog.user.username + "." : undefined} onClose={close}>
        <form className="space-y-3" onSubmit={(e) => {
          e.preventDefault();
          if (dialog?.kind !== "role") return;
          const u = dialog.user;
          void run(() => api.updateUser(u.id, { role: eRole, department: eRole === "department_worker" ? eDept : null }), "Role updated for " + u.username + ".");
        }}>
          <div className="space-y-1">
            <label htmlFor="er-role" className="text-sm font-medium">Role</label>
            <select id="er-role" className="input" value={eRole} onChange={(e) => setERole(e.target.value as Role)}>
              {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
            </select>
          </div>
          {eRole === "department_worker" && (
            <div className="space-y-1">
              <label htmlFor="er-dept" className="text-sm font-medium">Department</label>
              <select id="er-dept" className="input" value={eDept} onChange={(e) => setEDept(e.target.value)}>
                {Object.entries(DEPARTMENTS).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>
            </div>
          )}
          {formError && <p role="alert" className="rounded-md border border-danger/40 bg-danger/8 p-2 text-sm text-danger">{formError}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={busy}>Save changes</button>
          </div>
        </form>
      </Modal>
    </>
  );
}
