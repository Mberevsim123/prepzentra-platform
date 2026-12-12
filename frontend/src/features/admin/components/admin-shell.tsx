"use client";

import { ExternalLink, LogOut, Menu, ShieldAlert, ShieldX } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { EmptyState, Logo } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/overlays";
import { Alert, Skeleton } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { ROLE_LABELS, type RoleName } from "@/lib/permissions";
import { cn } from "@/lib/utils";
import { ADMIN_NAV, ALL_ITEMS } from "../nav";
import { StepUpProvider } from "./kit";

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { can } = useSession();
  return (
    <nav aria-label="Admin" className="space-y-5 px-2.5 py-4">
      {ADMIN_NAV.map((group) => {
        const items = group.items.filter((i) => i.anyOf.some(can));
        if (!items.length) return null;
        return (
          <div key={group.group}>
            <p className="px-3 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-[var(--admin-blush)]/75">{group.group}</p>
            <ul className="mt-1.5 space-y-0.5">
              {items.map(({ href, label, icon: Icon }) => {
                const active = href === "/admin" ? pathname === href : pathname.startsWith(href);
                return (
                  <li key={href}>
                    <Link
                      href={href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "group relative flex h-9 items-center gap-2.5 rounded-md px-3 text-sm transition-colors",
                        active
                          ? "bg-[var(--admin-blush)] font-semibold text-[var(--admin-ink)] shadow-[0_2px_8px_rgba(214,69,127,0.25)]"
                          : "text-[var(--admin-sidebar-text)] hover:bg-white/10 hover:text-white",
                      )}
                    >
                      <Icon
                        className={cn("size-[18px] shrink-0", active ? "text-[var(--admin-ink)]" : "text-[var(--admin-sidebar-text)] group-hover:text-[var(--admin-blush)]")}
                        strokeWidth={1.75}
                        aria-hidden
                      />
                      {label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

/**
 * Staff console frame. The client checks (signed in, admin.access, MFA enabled, per-page permission) only decide
 * what to render; the backend re-checks every request, including MFA-verified session and step-up.
 */
export function AdminShell({ children }: { children: React.ReactNode }) {
  const { status, user, isStaff, can, signOut } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = React.useState(false);

  // AdminLTE palette for the whole console (including dialogs rendered in portals) while an admin page is open.
  React.useEffect(() => {
    document.documentElement.classList.add("theme-adminlte");
    return () => document.documentElement.classList.remove("theme-adminlte");
  }, []);

  React.useEffect(() => {
    if (status === "anonymous") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [status, router, pathname]);

  // The single super admin may operate without MFA (backend SUPER_ADMIN_MFA_EXEMPT); everyone else needs it.
  const mfaOk = !!user && (user.mfa_enabled || user.roles.includes("super_admin"));

  const current = ALL_ITEMS.filter((i) => (i.href === "/admin" ? pathname === "/admin" : pathname.startsWith(i.href))).pop();

  let body: React.ReactNode = children;
  if (status !== "authenticated") body = <div className="space-y-4" aria-busy="true"><Skeleton className="h-8 w-64" /><Skeleton className="h-64 w-full" /></div>;
  else if (!isStaff) body = <EmptyState icon={ShieldX} title="Staff access only" description="The admin console is limited to PrepZentra staff accounts." action={<Button asChild variant="outline"><Link href="/">Back to site</Link></Button>} />;
  else if (!mfaOk)
    body = (
      <Alert tone="warning" icon={<ShieldAlert aria-hidden />} title="Turn on two-step verification to continue">
        <p>Every admin action requires an MFA-verified session.</p>
        <Button asChild size="sm" className="mt-3"><Link href="/account/security?enroll=1">Set up two-step verification</Link></Button>
      </Alert>
    );
  else if (current && !current.anyOf.some(can))
    body = <EmptyState icon={ShieldX} title="You don't have access to this section" description="Ask an administrator if your role should include it." />;

  return (
    <StepUpProvider>
      <div className="flex min-h-dvh bg-slate-50">
        <aside
          className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col overflow-y-auto bg-linear-to-b from-sidebar to-sidebar-2 shadow-[0_14px_28px_rgba(0,0,0,0.25),0_10px_10px_rgba(0,0,0,0.22)] lg:flex"
          aria-label="Admin sidebar"
        >
          <Link href="/admin" className="flex h-16 items-center gap-2 border-b border-[#4b545c] px-4" aria-label="Admin dashboard">
            <Logo inverted />
            <span className="rounded bg-[var(--admin-blush)] px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.12em] text-[var(--admin-ink)]">Admin</span>
          </Link>
          {isStaff && mfaOk ? <NavList /> : null}
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border bg-white px-4 sm:px-6">
            {isStaff && mfaOk ? (
              <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
                <SheetTrigger asChild>
                  <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open admin menu"><Menu /></Button>
                </SheetTrigger>
                <SheetContent title="Admin menu" side="left" dark>
                  <NavList onNavigate={() => setMenuOpen(false)} />
                </SheetContent>
              </Sheet>
            ) : null}
            <p className="truncate text-sm font-semibold text-navy-950">{current?.label ?? "Admin"}</p>
            <div className="ml-auto flex items-center gap-3">
              {user ? (
                <div className="hidden text-right sm:block">
                  <p className="text-sm font-medium leading-tight text-navy-950">{user.full_name ?? user.email}</p>
                  <p className="text-xs leading-tight text-slate-600">{user.roles.filter((r) => r !== "customer").map((r) => ROLE_LABELS[r as RoleName] ?? r).join(" · ")}</p>
                </div>
              ) : null}
              <Button asChild variant="ghost" size="sm"><Link href="/"><ExternalLink /> <span className="hidden sm:inline">View site</span></Link></Button>
              {user ? (
                <Button variant="outline" size="sm" onClick={async () => { await signOut(); router.replace("/login"); }}>
                  <LogOut /> <span className="hidden sm:inline">Sign out</span>
                </Button>
              ) : null}
            </div>
          </header>
          <main id="main" className="mx-auto w-full max-w-[96rem] flex-1 px-4 py-6 sm:px-6 lg:py-8">{body}</main>
        </div>
      </div>
    </StepUpProvider>
  );
}
