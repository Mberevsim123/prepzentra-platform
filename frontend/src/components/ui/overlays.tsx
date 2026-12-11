"use client";

/** Radix-based interactive primitives: Sheet (drawers), Modal (dialogs), Accordion (FAQ), Tabs, DropdownMenu. */

import { ChevronDown, X } from "lucide-react";
import { Accordion as A, Dialog, DropdownMenu as DM, Tabs as T } from "radix-ui";
import type * as React from "react";
import { cn } from "@/lib/utils";

// ---- Sheet
export const Sheet = Dialog.Root;
export const SheetTrigger = Dialog.Trigger;
export const SheetClose = Dialog.Close;

export function SheetContent({
  title,
  description,
  side = "right",
  dark = false,
  className,
  children,
}: {
  title: string;
  description?: string;
  side?: "left" | "right";
  /** Navy surface (admin navigation). */
  dark?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <Dialog.Portal>
      <Dialog.Overlay className="fixed inset-0 z-50 bg-navy-950/50" />
      <Dialog.Content
        className={cn(
          "fixed inset-y-0 z-50 flex w-[88vw] max-w-sm flex-col shadow-raised focus:outline-none",
          dark ? "bg-gradient-to-b from-sidebar to-sidebar-2" : "bg-white",
          side === "right" ? "right-0" : "left-0",
          className,
        )}
      >
        <div className={cn("flex items-center justify-between border-b px-5 py-4", dark ? "border-white/10" : "border-border")}>
          <Dialog.Title className={cn("text-base font-semibold", dark ? "text-white" : "text-navy-950")}>{title}</Dialog.Title>
          <Dialog.Close className={cn("rounded-md p-2", dark ? "text-navy-100 hover:bg-white/10" : "text-slate-600 hover:bg-slate-100")} aria-label="Close">
            <X className="size-5" />
          </Dialog.Close>
        </div>
        {description ? <Dialog.Description className="sr-only">{description}</Dialog.Description> : null}
        <div className="flex-1 overflow-y-auto">{children}</div>
      </Dialog.Content>
    </Dialog.Portal>
  );
}

// ---- Modal (centred dialog: confirmations, forms, step-up verification)
export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-navy-950/50" />
        <Dialog.Content
          className={cn(
            "fixed left-1/2 top-1/2 z-50 max-h-[90dvh] w-[92vw] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg bg-white p-6 shadow-raised focus:outline-none",
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4">
            <Dialog.Title className="text-lg font-semibold text-navy-950">{title}</Dialog.Title>
            <Dialog.Close className="-m-2 rounded-md p-2 text-slate-600 hover:bg-slate-100" aria-label="Close">
              <X className="size-5" />
            </Dialog.Close>
          </div>
          {description ? (
            <Dialog.Description className="mt-1 text-sm text-slate-600">{description}</Dialog.Description>
          ) : (
            <Dialog.Description className="sr-only">{title}</Dialog.Description>
          )}
          <div className="mt-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

// ---- Accordion
export function Accordion({ items, className }: { items: { q: string; a: React.ReactNode }[]; className?: string }) {
  return (
    <A.Root type="multiple" className={cn("divide-y divide-border rounded-lg border border-border bg-white", className)}>
      {items.map((item, idx) => (
        <A.Item key={item.q} value={`item-${idx}`}>
          <A.Header>
            <A.Trigger className="group flex w-full items-center justify-between gap-4 px-5 py-4 text-left text-[15px] font-semibold text-navy-950 hover:bg-slate-50">
              {item.q}
              <ChevronDown className="size-5 shrink-0 text-slate-500 transition-transform group-data-[state=open]:rotate-180" aria-hidden />
            </A.Trigger>
          </A.Header>
          <A.Content className="px-5 pb-5 text-[15px] leading-relaxed text-slate-700">{item.a}</A.Content>
        </A.Item>
      ))}
    </A.Root>
  );
}

// ---- Tabs
export const Tabs = T.Root;

export function TabsList({ className, ...props }: React.ComponentProps<typeof T.List>) {
  return <T.List className={cn("flex gap-1 overflow-x-auto border-b border-border", className)} {...props} />;
}

export function TabsTrigger({ className, ...props }: React.ComponentProps<typeof T.Trigger>) {
  return (
    <T.Trigger
      className={cn(
        "-mb-px shrink-0 border-b-2 border-transparent px-4 py-3 text-sm font-semibold text-slate-600 hover:text-navy-900 data-[state=active]:border-cta data-[state=active]:text-navy-950",
        className,
      )}
      {...props}
    />
  );
}

export const TabsContent = T.Content;

// ---- Dropdown menu
export const DropdownMenu = DM.Root;
export const DropdownMenuTrigger = DM.Trigger;

export function DropdownMenuContent({ className, ...props }: React.ComponentProps<typeof DM.Content>) {
  return (
    <DM.Portal>
      <DM.Content
        sideOffset={8}
        align="end"
        className={cn("z-50 min-w-56 rounded-lg border border-border bg-white p-1.5 shadow-raised", className)}
        {...props}
      />
    </DM.Portal>
  );
}

export function DropdownMenuItem({ className, ...props }: React.ComponentProps<typeof DM.Item>) {
  return (
    <DM.Item
      className={cn(
        "flex cursor-pointer items-center gap-2.5 rounded-md px-3 py-2 text-sm text-navy-900 outline-none data-[highlighted]:bg-sun-50 data-[highlighted]:text-navy-950 [&_svg]:size-4 [&_svg]:text-slate-500 data-[highlighted]:[&_svg]:text-sun-700",
        className,
      )}
      {...props}
    />
  );
}

export const DropdownMenuSeparator = () => <DM.Separator className="my-1.5 h-px bg-border" />;

export function DropdownMenuLabel({ className, ...props }: React.ComponentProps<typeof DM.Label>) {
  return <DM.Label className={cn("px-3 py-2 text-xs font-medium text-slate-500", className)} {...props} />;
}
