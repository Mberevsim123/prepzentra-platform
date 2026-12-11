"use client";

import { Bot } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/overlays";
import { AssistantPanel } from "@/features/account/components/assistant";
import { useSession } from "@/features/auth/session-provider";

/**
 * Site-wide entry point to the PrepZentra assistant (bottom-right). Signed-in users open it in a side panel;
 * visitors are sent to sign in first, because the assistant answers about their own orders and downloads.
 * Access is still decided by the server (assistant.use + the support agent being active).
 */
export function AssistantLauncher() {
  const { status, can } = useSession();
  const pathname = usePathname();
  if (pathname.startsWith("/account/support") || pathname.startsWith("/checkout")) return null;

  const button = (
    <span className="flex items-center gap-2 rounded-full bg-navy-900 p-2 text-sm font-semibold text-white shadow-raised ring-2 ring-sun-400/70 transition hover:bg-navy-800 sm:py-3 sm:pl-3 sm:pr-5">
      <span className="flex size-10 items-center justify-center rounded-full bg-sun-400 text-navy-950 sm:size-8"><Bot className="size-5" aria-hidden /></span>
      <span className="hidden sm:inline">Ask PrepZentra</span>
    </span>
  );

  return (
    <div className="fixed bottom-4 right-4 z-40 print:hidden sm:bottom-5 sm:right-5">
      {status === "authenticated" && can("assistant.use") ? (
        <Sheet>
          <SheetTrigger aria-label="Open the PrepZentra assistant" className="rounded-full">{button}</SheetTrigger>
          <SheetContent title="PrepZentra assistant" description="Ask about your orders, payments, downloads or which materials to use." className="max-w-xl sm:w-[34rem]">
            <div className="p-4"><AssistantPanel /></div>
          </SheetContent>
        </Sheet>
      ) : status === "anonymous" ? (
        <Link href="/login?next=/account/support" aria-label="Sign in to ask the PrepZentra assistant" className="rounded-full">{button}</Link>
      ) : null}
    </div>
  );
}
