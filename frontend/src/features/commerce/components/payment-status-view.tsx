"use client";

import { CircleCheck, CircleX, Clock3, GraduationCap, LibraryBig, Loader2, ReceiptText, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import * as React from "react";
import { PaymentStatusBadge } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Card } from "@/components/ui/primitives";
import { RequireAuth } from "@/features/auth/require-auth";
import type { Order, Payment, PaymentStatus } from "@/lib/api/types";
import { settleIdempotencyKey } from "@/lib/idempotency";
import { formatDateTime, formatNaira } from "@/lib/utils";
import { getOrder, getPayment, recallPayment } from "../api";
import { useCart } from "../cart-provider";
import { usePayOrder } from "../use-pay-order";

const FINAL_FAILED: PaymentStatus[] = ["FAILED", "ABANDONED", "CANCELLED"];
/**
 * Back-off between automatic checks (~2 minutes in total). Each check asks the backend to verify with Paystack,
 * which allows 10 verifications per minute per user; this schedule makes at most 9 in any minute, leaving room
 * for a manual "Check again".
 */
const POLL_DELAYS_MS = [2000, 3000, 4000, 5000, 6000, 8000, 10_000, 10_000, 15_000, 15_000, 20_000, 30_000];
const POLL_LIMIT = POLL_DELAYS_MS.length;

export function PaymentStatusView() {
  return (
    <RequireAuth>
      <PaymentStatus />
    </RequireAuth>
  );
}

function PaymentStatus() {
  const params = useSearchParams();
  // Paystack appends both `reference` and `trxref`.
  const reference = (params.get("reference") ?? params.get("trxref") ?? "").slice(0, 64);
  const { reload: reloadCart } = useCart();
  const { retry, paying, error: payError } = usePayOrder();
  const [payment, setPayment] = React.useState<Payment | null>(null);
  const [order, setOrder] = React.useState<Order | null>(null);
  const [missing, setMissing] = React.useState(false);
  const [polls, setPolls] = React.useState(0);
  const [checking, setChecking] = React.useState(false);

  const check = React.useCallback(async () => {
    if (!reference) return;
    setChecking(true);
    try {
      const remembered = recallPayment(reference);
      const p = await getPayment({ id: remembered?.id, reference });
      if (!p) setMissing(true);
      else setPayment(p);
    } catch {
      /* transient (network, rate limit): the back-off schedule retries */
    } finally {
      setChecking(false);
      setPolls((n) => n + 1);
    }
  }, [reference]);

  React.useEffect(() => {
    void check();
  }, [check]);

  const status = payment?.status;
  const settled = status === "SUCCEEDED" || (status && FINAL_FAILED.includes(status)) || status === "REFUNDED";

  React.useEffect(() => {
    if (!reference || missing || settled || polls >= POLL_LIMIT) return;
    const t = window.setTimeout(() => void check(), POLL_DELAYS_MS[polls] ?? 30_000);
    return () => window.clearTimeout(t);
  }, [check, missing, polls, reference, settled]);

  // A final outcome ends this payment attempt: a retry must use a fresh idempotency key.
  React.useEffect(() => {
    if (!payment || !settled) return;
    settleIdempotencyKey(`payment:${payment.order_id}`);
    settleIdempotencyKey(`retry:${payment.id}`);
    if (status === "SUCCEEDED") {
      sessionStorage.removeItem("pz:checkout:order");
      void reloadCart();
    }
  }, [payment, settled, status, reloadCart]);

  // What was bought decides the words and where to go next; the payment itself does not say.
  const orderId = payment?.order_id;
  React.useEffect(() => {
    if (orderId) getOrder(orderId).then(setOrder, () => undefined);
  }, [orderId]);
  const practice = order?.sale_kind === "EXAM_SUBSCRIPTION";

  if (!reference || missing) {
    return (
      <StatusCard icon={<CircleX className="size-7" />} tone="danger" title="We couldn't find this payment">
        <p>
          If you were charged, don't pay again — your order history shows every confirmed payment, and our support team can
          trace it with your bank reference.
        </p>
        <Actions>
          <Button asChild>
            <Link href="/account/orders">View my orders</Link>
          </Button>
          <Button asChild variant="outline">
            <Link href="/contact?topic=payment">Contact support</Link>
          </Button>
        </Actions>
      </StatusCard>
    );
  }

  if (!payment) {
    return (
      <StatusCard icon={<Loader2 className="size-7 animate-spin" />} tone="pending" title="Checking your payment…">
        <p>This usually takes a few seconds.</p>
      </StatusCard>
    );
  }

  if (status === "SUCCEEDED") {
    return (
      <StatusCard icon={<CircleCheck className="size-7" />} tone="success" title="Payment confirmed">
        <p>
          {practice
            ? "Your examination practice subscription is ready. A receipt has been issued to your account."
            : "Your materials are in your library. Any PDF still being prepared will be available when it is ready. A receipt has been issued to your account."}
        </p>
        <PaymentFacts payment={payment} />
        <Actions>
          <Button asChild>
            {practice ? (
              <Link href="/account/practice">
                <GraduationCap /> Go to my practice
              </Link>
            ) : (
              <Link href="/account/library">
                <LibraryBig /> Go to my library
              </Link>
            )}
          </Button>
          <Button asChild variant="outline">
            <Link href="/account/receipts">
              <ReceiptText /> View receipt
            </Link>
          </Button>
        </Actions>
      </StatusCard>
    );
  }

  if (status && FINAL_FAILED.includes(status)) {
    return (
      <StatusCard icon={<CircleX className="size-7" />} tone="danger" title="Payment was not completed">
        <p>{payment.failure_reason ?? "The payment was cancelled or declined. You have not been charged for this attempt."}</p>
        <PaymentFacts payment={payment} />
        {payError ? (
          <Alert tone="danger" className="mt-4 text-left">
            {payError.message}
          </Alert>
        ) : null}
        <Actions>
          <Button loading={paying} onClick={() => retry(payment)}>
            <RotateCcw /> Try again
          </Button>
          <Button asChild variant="outline">
            <Link href={`/account/orders/${payment.order_id}`}>View order</Link>
          </Button>
        </Actions>
      </StatusCard>
    );
  }

  const gaveUp = polls >= POLL_LIMIT;
  return (
    <StatusCard
      icon={gaveUp ? <Clock3 className="size-7" /> : <Loader2 className="size-7 animate-spin" />}
      tone="pending"
      title={gaveUp ? "Your payment is still being confirmed" : "Confirming your payment…"}
    >
      <p>
        {gaveUp
          ? "Some banks take a few minutes to confirm. Please don't pay again — we'll unlock your purchase automatically once Paystack confirms."
          : "Please keep this page open. We're waiting for confirmation from Paystack."}
      </p>
      <PaymentFacts payment={payment} />
      <Actions>
        <Button variant="outline" loading={checking} onClick={() => void check()}>
          Check again
        </Button>
        <Button asChild variant="ghost">
          <Link href="/account/orders">View my orders</Link>
        </Button>
      </Actions>
    </StatusCard>
  );
}

const TONES = {
  success: "bg-emerald-50 text-emerald-800",
  danger: "bg-red-50 text-red-700",
  pending: "bg-amber-50 text-amber-800",
} as const;

function StatusCard({
  icon,
  tone,
  title,
  children,
}: {
  icon: React.ReactNode;
  tone: keyof typeof TONES;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Card className="p-6 text-center sm:p-10">
      <span className={`mx-auto flex size-14 items-center justify-center rounded-full ${TONES[tone]}`} aria-hidden>
        {icon}
      </span>
      {/* role=status announces each state change to screen readers without stealing focus. */}
      <div role="status" aria-live="polite">
        <h1 className="mt-5 text-2xl font-bold text-navy-950">{title}</h1>
        <div className="mx-auto mt-2 max-w-md text-[15px] leading-relaxed text-slate-600">{children}</div>
      </div>
    </Card>
  );
}

function PaymentFacts({ payment }: { payment: Payment }) {
  return (
    <dl className="mx-auto mt-6 grid max-w-sm gap-2 rounded-lg border border-border bg-slate-50 p-4 text-left text-sm">
      <div className="flex justify-between gap-4">
        <dt className="text-slate-600">Amount</dt>
        <dd className="font-semibold tabular-nums text-navy-950">{formatNaira(payment.amount_kobo, { exact: true })}</dd>
      </div>
      <div className="flex justify-between gap-4">
        <dt className="text-slate-600">Payment ID</dt>
        <dd className="break-all font-mono text-xs text-navy-950">{payment.short_ref}</dd>
      </div>
      <div className="flex justify-between gap-4">
        <dt className="text-slate-600">Status</dt>
        <dd>
          <PaymentStatusBadge status={payment.status} />
        </dd>
      </div>
      {payment.paid_at ? (
        <div className="flex justify-between gap-4">
          <dt className="text-slate-600">Paid</dt>
          <dd className="text-navy-950">{formatDateTime(payment.paid_at)}</dd>
        </div>
      ) : null}
    </dl>
  );
}

function Actions({ children }: { children: React.ReactNode }) {
  return <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">{children}</div>;
}
