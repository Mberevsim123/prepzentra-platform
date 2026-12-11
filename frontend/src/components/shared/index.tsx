import { AlertTriangle, ChevronRight, type LucideIcon } from "lucide-react";
import Link from "next/link";
import type * as React from "react";
import { Badge, Container } from "@/components/ui/primitives";
import type { OrderStatus, PaymentStatus } from "@/lib/api/types";
import { cn, formatNaira } from "@/lib/utils";

export function Logo({ className, inverted = false }: { className?: string; inverted?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2 font-semibold tracking-tight", className)}>
      <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
        <rect width="32" height="32" rx="8" className={inverted ? "fill-white" : "fill-navy-900"} />
        <path d="M10 22V10h6.5a4 4 0 0 1 0 8H13" fill="none" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" className={inverted ? "stroke-navy-900" : "stroke-white"} />
        <circle cx="21.5" cy="21.5" r="2.5" className="fill-emerald-500" />
      </svg>
      <span className={cn("text-lg", inverted ? "text-white" : "text-navy-950")}>
        Prep<span className={inverted ? "text-emerald-300" : "text-emerald-700"}>Zentra</span>
      </span>
    </span>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb">
      <ol className="flex flex-wrap items-center gap-1 text-sm text-slate-600">
        {items.map((item, idx) => (
          <li key={item.label} className="flex items-center gap-1">
            {idx > 0 ? <ChevronRight className="size-4 text-slate-400" aria-hidden /> : null}
            {item.href ? (
              <Link href={item.href} className="hover:text-navy-900 hover:underline underline-offset-4">
                {item.label}
              </Link>
            ) : (
              <span aria-current="page" className="font-medium text-navy-900">
                {item.label}
              </span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

export function PageHeader({
  title,
  description,
  eyebrow,
  breadcrumbs,
  actions,
  className,
}: {
  title: string;
  description?: React.ReactNode;
  eyebrow?: string;
  breadcrumbs?: { label: string; href?: string }[];
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("border-b border-border bg-slate-50/70", className)}>
      <Container className="py-8 sm:py-10">
        {breadcrumbs ? <Breadcrumbs items={breadcrumbs} /> : null}
        <div className="mt-3 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-3xl">
            {eyebrow ? <p className="text-sm font-semibold text-emerald-800">{eyebrow}</p> : null}
            <h1 className="mt-1 text-2xl font-bold text-navy-950 sm:text-3xl">{title}</h1>
            {description ? <div className="mt-2 text-[15px] leading-relaxed text-slate-600 sm:text-base">{description}</div> : null}
          </div>
          {actions ? <div className="flex shrink-0 gap-2">{actions}</div> : null}
        </div>
      </Container>
    </header>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center rounded-lg border border-dashed border-slate-300 bg-white px-6 py-14 text-center", className)}>
      <span className="flex size-12 items-center justify-center rounded-full bg-navy-50 text-navy-700">
        <Icon className="size-6" aria-hidden />
      </span>
      <h2 className="mt-4 text-base font-semibold text-navy-950">{title}</h2>
      {description ? <p className="mt-1.5 max-w-md text-sm leading-relaxed text-slate-600">{description}</p> : null}
      {action ? <div className="mt-6">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return (
    <div role="alert" className="flex flex-col items-center rounded-lg border border-red-200 bg-red-50/60 px-6 py-12 text-center">
      <AlertTriangle className="size-8 text-red-700" aria-hidden />
      <h2 className="mt-3 text-base font-semibold text-navy-950">{title}</h2>
      <p className="mt-1.5 max-w-md text-sm text-slate-700">{description}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function Price({ kobo, className }: { kobo: number; className?: string }) {
  return <span className={cn("font-bold tabular-nums text-navy-950", className)}>{formatNaira(kobo)}</span>;
}

const ORDER_TONE: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral" | "navy" }> = {
  PENDING_PAYMENT: { label: "Awaiting payment", tone: "warning" },
  PAID: { label: "Paid", tone: "success" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
  EXPIRED: { label: "Expired", tone: "neutral" },
  PARTIALLY_REFUNDED: { label: "Partly refunded", tone: "navy" },
  REFUNDED: { label: "Refunded", tone: "navy" },
};

export function OrderStatusBadge({ status }: { status: OrderStatus | string }) {
  const s = ORDER_TONE[status] ?? { label: status, tone: "neutral" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

const PAYMENT_TONE: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral" | "navy" }> = {
  INITIATED: { label: "Started", tone: "neutral" },
  PENDING: { label: "Pending", tone: "warning" },
  UNKNOWN: { label: "Confirming", tone: "warning" },
  SUCCEEDED: { label: "Successful", tone: "success" },
  FAILED: { label: "Failed", tone: "danger" },
  ABANDONED: { label: "Abandoned", tone: "neutral" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
  PARTIALLY_REFUNDED: { label: "Partly refunded", tone: "navy" },
  REFUNDED: { label: "Refunded", tone: "navy" },
};

export function PaymentStatusBadge({ status }: { status: PaymentStatus | string }) {
  const s = PAYMENT_TONE[status] ?? { label: status, tone: "neutral" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function SectionHeading({
  title,
  description,
  action,
  id,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  id?: string;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        <h2 id={id} className="text-xl font-bold text-navy-950 sm:text-2xl">
          {title}
        </h2>
        {description ? <p className="mt-1.5 text-[15px] text-slate-600">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}
