"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Activity, Building2, Cpu, LayoutDashboard, LogOut, Users, PlusCircle, ScrollText, ShieldAlert, Ticket, UserCog } from "lucide-react";
import { useAuth } from "@/features/auth/auth-provider";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { ThemeToggle } from "@/features/theme";
import { DEPARTMENTS, ROLE_LABELS } from "@/lib/format";
import type { HealthInfo, Role } from "@/lib/types";
import { cn } from "@/lib/utils";

interface NavItem { href: string; label: string; icon: React.ElementType; roles: Role[] }

export default function ConsoleLayout({ children }: { children: React.ReactNode }) {
  const { session, ready, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [health, setHealth] = useState<HealthInfo | null>(null);

  useEffect(() => {
    let active = true;
    api.health().then((h) => { if (active) setHealth(h); }).catch(() => {});
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (ready && !session) router.replace("/login");
  }, [ready, session, router]);

  if (!ready || !session) {
    return <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground" role="status">Loading console…</div>;
  }
  const user = session.user;
  const nav: NavItem[] = [
    { href: "/dashboard", label: "Overview", icon: LayoutDashboard, roles: ["admin", "operator", "auditor"] },
    ...(user.department_id ? [{ href: `/departments/${user.department_id}`, label: "My department", icon: Building2, roles: ["department_worker"] as Role[] }] : []),
    { href: "/tickets", label: "Tickets", icon: Ticket, roles: ["admin", "operator", "auditor", "department_worker"] },
    { href: "/customers", label: "Customers", icon: Users, roles: ["admin", "operator", "auditor", "department_worker"] },
    { href: "/submit", label: "Submit event", icon: PlusCircle, roles: ["admin", "operator"] },
    { href: "/audit", label: "Audit trail", icon: ScrollText, roles: ["admin", "auditor"] },
    { href: "/security", label: "Security", icon: ShieldAlert, roles: ["admin"] },
    { href: "/admin/users", label: "Users", icon: UserCog, roles: ["admin"] },
  ];
  const items = nav.filter((n) => n.roles.includes(user.role));

  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-card focus:p-2">Skip to content</a>
      <header className="sticky top-0 z-40 border-b border-border bg-card/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-4 px-4 md:h-14 md:flex-nowrap">
          <Link href={items[0]?.href ?? "/tickets"} className="flex h-14 items-center gap-2 font-semibold">
            <Activity className="h-5 w-5 text-primary" aria-hidden="true" /> Sentinels
          </Link>
          <nav aria-label="Main" className="order-last -mx-4 flex w-[calc(100%+2rem)] items-center gap-1 overflow-x-auto border-t border-border px-4 py-2 md:order-none md:mx-0 md:w-auto md:flex-1 md:border-0 md:p-0">
            {items.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(href + "/");
              return (
                <Link key={href} href={href} aria-current={active ? "page" : undefined}
                  className={cn("flex items-center gap-2 whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium",
                    active ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
                  <Icon className="h-4 w-4" aria-hidden="true" /> {label}
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            {health && (
              <span className="hidden lg:inline-flex" data-testid="llm-provider-badge" title={`AI provider: ${health.llm_provider} (${health.llm_model}) · v${health.version}`}>
                <Badge tone={health.llm_provider === "groq" ? "info" : "neutral"}>
                  <Cpu className="h-3 w-3" aria-hidden="true" />
                  {health.llm_provider === "groq" ? `Groq · ${health.llm_model}` : "Mock (offline)"}
                </Badge>
              </span>
            )}
            <div className="hidden text-right text-xs leading-tight md:block">
              <p className="font-semibold">{user.full_name || user.username}</p>
              <p className="text-muted-foreground">
                {ROLE_LABELS[user.role]}{user.department_id ? ` · ${DEPARTMENTS[user.department_id]}` : ""}
              </p>
            </div>
            <ThemeToggle />
            <button className="btn-secondary px-2" onClick={() => logout()} aria-label="Sign out">
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-[1440px] flex-1 p-4 md:p-6">{children}</main>
    </div>
  );
}
