"use client";

import {
  Award,
  BookOpen,
  BrainCircuit,
  Bot,
  GraduationCap,
  HeartHandshake,
  Landmark,
  LayoutDashboard,
  Library,
  LogOut,
  Menu,
  NotebookPen,
  Newspaper,
  PencilRuler,
  Receipt,
  Search,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Stethoscope,
  User,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { Logo } from "@/components/shared";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  Sheet,
  SheetClose,
  SheetContent,
  SheetTrigger,
} from "@/components/ui/overlays";
import { Container } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { useCart } from "@/features/commerce/cart-provider";
import { cn } from "@/lib/utils";

/** Main navigation: the desktop bar under the search and the mobile menu. FAQ and support live in the footer. */
export const NAV = [
  { href: "/jamb", label: "JAMB", icon: GraduationCap },
  { href: "/waec", label: "WAEC", icon: NotebookPen },
  { href: "/neco", label: "NECO", icon: PencilRuler },
  { href: "/aptitude-tests", label: "Aptitude Tests", icon: BrainCircuit },
  { href: "/scholarships", label: "Scholarships", icon: Award },
  { href: "/nursing", label: "School of Nursing", icon: Stethoscope },
  { href: "/civil-service", label: "Civil Service", icon: Landmark },
  { href: "/blog", label: "Blog", icon: Newspaper },
] as const;

const CATEGORY_BAR = NAV;

function UtilityStrip() {
  return (
    <div className="hidden bg-navy-950 text-[13px] text-navy-200 md:block">
      <Container className="flex h-9 items-center justify-between gap-4">
        <p className="flex items-center gap-2">
          <ShieldCheck className="size-3.5 text-emerald-300" aria-hidden />
          Free previews · Secure Paystack checkout · Downloads in your library
        </p>
        <ul className="flex items-center gap-5">
          <li>
            <Link href="/account/orders" className="hover:text-white">
              Track an order
            </Link>
          </li>
          <li>
            <Link href="/account/library" className="hover:text-white">
              My library
            </Link>
          </li>
        </ul>
      </Container>
    </div>
  );
}

function SearchForm({ className, onDone }: { className?: string; onDone?: () => void }) {
  const router = useRouter();
  const id = React.useId();
  return (
    <form
      role="search"
      className={cn("relative", className)}
      onSubmit={(e) => {
        e.preventDefault();
        const q = new FormData(e.currentTarget).get("q")?.toString().trim();
        router.push(q ? `/search?q=${encodeURIComponent(q)}` : "/materials");
        onDone?.();
      }}
    >
      <label htmlFor={id} className="sr-only">
        Search materials and jobs
      </label>
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden />
      <input
        id={id}
        name="q"
        type="search"
        placeholder="Search exams, schools, employers, jobs"
        className="h-10 w-full rounded-md border border-slate-300 bg-slate-50 pl-9 pr-3 text-sm text-navy-950 placeholder:text-slate-500 hover:border-slate-400 focus:bg-white"
      />
    </form>
  );
}

function AccountMenu() {
  const { user, signOut, isStaff } = useSession();
  const router = useRouter();
  if (!user) return null;
  const initials = (user.full_name ?? user.email)
    .split(/[\s@]/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="flex size-10 items-center justify-center rounded-full bg-navy-900 text-sm font-semibold text-white hover:bg-navy-800"
        aria-label="Account menu"
      >
        {initials}
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuLabel>
          <span className="block truncate font-semibold text-navy-950">{user.full_name ?? "My account"}</span>
          <span className="block truncate">{user.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => router.push("/account")}>
          <LayoutDashboard /> Dashboard
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/practice")}>
          <GraduationCap /> My practice
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/library")}>
          <Library /> My library
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/orders")}>
          <ShoppingCart /> Orders
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/receipts")}>
          <Receipt /> Receipts
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => router.push("/account/support")}>
          <Bot /> AI assistant
        </DropdownMenuItem>
        {isStaff ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => router.push("/admin")}>
              <ShieldCheck /> Admin console
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => router.push("/admin/agents")}>
              <Sparkles /> AI agents
            </DropdownMenuItem>
          </>
        ) : null}
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onSelect={async () => {
            await signOut();
            router.push("/");
          }}
        >
          <LogOut /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function SiteHeader() {
  const pathname = usePathname();
  const { status } = useSession();
  const { count } = useCart();
  // The blog also owns individual posts (/jobs/<slug>) and old /jobs links.
  const isActive = (href: string) =>
    pathname === href || pathname.startsWith(`${href}/`) || (href === "/blog" && pathname.startsWith("/jobs"));

  return (
    <header className="site-chrome sticky top-0 z-40 border-b md:-top-9 border-border bg-white/95 backdrop-blur supports-[backdrop-filter]:bg-white/85">
      <UtilityStrip />
      <Container className="flex h-16 items-center gap-4">
        <Link href="/" className="shrink-0 rounded-md" aria-label="PrepZentra home">
          <Logo />
        </Link>

        <SearchForm className="mx-auto hidden w-full max-w-xl md:block" />

        <div className="ml-auto flex items-center gap-1.5 md:ml-0">
          <Link
            href="/cart"
            className="relative flex size-10 items-center justify-center rounded-md text-navy-900 hover:bg-slate-100"
            aria-label={count ? `Cart, ${count} item${count === 1 ? "" : "s"}` : "Cart"}
          >
            <ShoppingCart className="size-5" aria-hidden />
            {count ? (
              <span className="absolute right-0.5 top-0.5 flex min-w-5 items-center justify-center rounded-full bg-sun-400 px-1 text-[11px] font-bold text-navy-950">
                {count}
              </span>
            ) : null}
          </Link>

          {status === "authenticated" ? (
            <AccountMenu />
          ) : status === "anonymous" ? (
            <div className="hidden items-center gap-1.5 sm:flex">
              <Button asChild variant="ghost" size="sm">
                <Link href="/login">Sign in</Link>
              </Button>
              <Button asChild size="sm">
                <Link href="/register">Create account</Link>
              </Button>
            </div>
          ) : (
            <span className="size-10" aria-hidden />
          )}

          <Sheet>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu">
                <Menu className="size-5" />
              </Button>
            </SheetTrigger>
            <SheetContent title="Menu" description="Site navigation">
              <div className="space-y-6 p-5">
                <SheetClose asChild>
                  <span className="block">
                    <SearchForm />
                  </span>
                </SheetClose>
                <nav aria-label="Mobile">
                  <ul className="space-y-1">
                    {NAV.map(({ href, label, icon: Icon }) => (
                      <li key={href}>
                        <SheetClose asChild>
                          <Link
                            href={href}
                            aria-current={isActive(href) ? "page" : undefined}
                            className={cn(
                              "flex items-center gap-3 rounded-md px-3 py-3 text-[15px] font-medium text-navy-900 hover:bg-slate-100",
                              isActive(href) && "bg-sun-50 font-semibold shadow-[inset_3px_0_0_var(--color-sun-500)]",
                            )}
                          >
                            <Icon className="size-5 text-slate-500" aria-hidden /> {label}
                          </Link>
                        </SheetClose>
                      </li>
                    ))}
                  </ul>
                </nav>
                <div className="border-t border-border pt-5">
                  {status === "authenticated" ? (
                    <SheetClose asChild>
                      <Button asChild variant="outline" className="w-full">
                        <Link href="/account">
                          <User /> My account
                        </Link>
                      </Button>
                    </SheetClose>
                  ) : (
                    <div className="grid gap-2">
                      <SheetClose asChild>
                        <Button asChild>
                          <Link href="/register">Create account</Link>
                        </Button>
                      </SheetClose>
                      <SheetClose asChild>
                        <Button asChild variant="outline">
                          <Link href="/login">Sign in</Link>
                        </Button>
                      </SheetClose>
                    </div>
                  )}
                </div>
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </Container>
      <nav aria-label="Primary" className="hidden border-t border-border lg:block">
        <Container>
          <ul className="flex h-12 items-center justify-center xl:gap-3">
            {CATEGORY_BAR.map(({ href, label, icon: Icon }) => (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={isActive(href) ? "page" : undefined}
                  className={cn(
                    "relative flex h-12 items-center gap-2 whitespace-nowrap px-2.5 text-sm xl:px-3 xl:text-[15px] font-semibold text-navy-900 hover:text-navy-950",
                    "after:absolute after:inset-x-3 after:bottom-0 after:h-0.5 after:rounded-full after:bg-transparent hover:after:bg-slate-300",
                    isActive(href) && "font-bold text-navy-950 after:h-[3px] after:bg-sun-500 hover:after:bg-sun-500",
                  )}
                >
                  <Icon className="size-5 text-emerald-700" strokeWidth={2.25} aria-hidden />
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </Container>
      </nav>
    </header>
  );
}
