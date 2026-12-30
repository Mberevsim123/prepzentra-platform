"use client";

import { Bot, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Dialog } from "radix-ui";
import { AssistantPanel } from "@/features/account/components/assistant";
import { useSession } from "@/features/auth/session-provider";

/**
 * Site-wide entry point to the PrepZentra assistant (bottom-right). Signed-in users open a compact chat;
 * visitors are sent to sign in first, because the assistant answers about their own orders and downloads.
 * Hidden during practice, where it would cover the questions.
 * Access is still decided by the server (assistant.use + the support agent being active).
 */
export function AssistantLauncher() {
  const { status, can } = useSession();
  const pathname = usePathname();
  if (pathname.startsWith("/account/support") || pathname.startsWith("/checkout") || pathname.startsWith("/practice/sessions")) return null;

  const button = (
    <span className="flex items-center gap-2 rounded-full bg-navy-900 p-2 text-sm font-semibold text-white shadow-raised ring-2 ring-sun-400/70 transition hover:bg-navy-800 sm:py-3 sm:pl-3 sm:pr-5">
      <span className="flex size-10 items-center justify-center rounded-full bg-sun-400 text-navy-950 sm:size-8"><Bot className="size-5" aria-hidden /></span>
      <span className="hidden sm:inline">Ask PrepZentra</span>
    </span>
  );

  return (
    <div className="fixed bottom-4 right-4 z-40 print:hidden sm:bottom-5 sm:right-5">
      {status === "authenticated" && can("assistant.use") ? (
        <Dialog.Root modal={false}>
          <Dialog.Trigger aria-label="Open the PrepZentra assistant" className="rounded-full">{button}</Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Content
              className="fixed bottom-20 right-4 z-50 h-[min(32rem,calc(100dvh-6rem))] w-[min(23rem,calc(100vw-2rem))] overflow-hidden rounded-2xl border border-border bg-white shadow-2xl focus:outline-none sm:bottom-24 sm:right-5"
              onInteractOutside={(event) => event.preventDefault()}
            >
              <Dialog.Title className="sr-only">PrepZentra assistant</Dialog.Title>
              <Dialog.Description className="sr-only">Ask about your orders, payments, downloads or which materials to use.</Dialog.Description>
              <Dialog.Close aria-label="Close assistant" className="absolute right-3 top-3 z-10 rounded-full p-2 text-white/90 hover:bg-white/15 focus-visible:outline-white">
                <X className="size-5" aria-hidden />
              </Dialog.Close>
              <AssistantPanel compact />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      ) : status === "anonymous" ? (
        <Link href="/login?next=/account/support" aria-label="Sign in to ask the PrepZentra assistant" className="rounded-full">{button}</Link>
      ) : null}
    </div>
  );
}
