"use client";

import { Bot, GraduationCap, LayoutDashboard, LibraryBig, Lock, ReceiptText, ShieldCheck, ShoppingBag, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/account", label: "Overview", icon: LayoutDashboard },
  { href: "/account/practice", label: "My practice", icon: GraduationCap },
  { href: "/account/library", label: "My materials", icon: LibraryBig },
  { href: "/account/orders", label: "Orders", icon: ShoppingBag },
  { href: "/account/receipts", label: "Receipts", icon: ReceiptText },
  { href: "/account/profile", label: "Profile", icon: UserRound },
  { href: "/account/security", label: "Security", icon: ShieldCheck },
  { href: "/account/privacy", label: "Privacy & data", icon: Lock },
  { href: "/account/support", label: "Help & AI assistant", icon: Bot },
];

export function AccountNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Account">
      <ul className="-mx-4 flex gap-1 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-col lg:px-0">
        {LINKS.map(({ href, label, icon: Icon }) => {
          const active = href === "/account" ? pathname === href : pathname.startsWith(href);
          return (
            <li key={href} className="shrink-0">
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-10 items-center gap-2.5 rounded-md px-3 text-sm font-medium transition-colors",
                  active
                    ? "bg-navy-900 text-white shadow-[inset_3px_0_0_var(--color-sun-400)] [&_svg]:text-sun-300"
                    : "text-slate-700 hover:bg-slate-100 hover:text-navy-950",
                )}
              >
                <Icon className="size-4" aria-hidden />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
