"use client";

import { CircleAlert, FileText, ShoppingCart } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { EmptyState, Price } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Card, Skeleton } from "@/components/ui/primitives";
import { VerificationBanner } from "@/features/account/components/verification-banner";
import { RequireAuth } from "@/features/auth/require-auth";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import type { Order } from "@/lib/api/types";
import { idempotencyKeyFor, settleIdempotencyKey } from "@/lib/idempotency";
import { formatNaira } from "@/lib/utils";
import { createOrder } from "../api";
import { useCart } from "../cart-provider";
import { usePayOrder } from "../use-pay-order";
import { OrderSummary } from "./order-summary";

const PENDING_ORDER = "pz:checkout:order";

export function CheckoutView() {
  return (
    <RequireAuth>
      <Checkout />
    </RequireAuth>
  );
}

function Checkout() {
  const { user, refresh } = useSession();
  const unverified = !!user && !user.verified_at;
  const { cart, loading, reload } = useCart();
  const { pay, paying, error: payError } = usePayOrder();
  const [order, setOrder] = React.useState<Order | null>(null);
  const [creating, setCreating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [accepted, setAccepted] = React.useState(false);

  // An order created earlier in this tab (e.g. the redirect failed) is resumed instead of creating another.
  React.useEffect(() => {
    try {
      const stored = sessionStorage.getItem(PENDING_ORDER);
      if (stored) setOrder(JSON.parse(stored) as Order);
    } catch {
      /* ignore */
    }
  }, []);

  const lines = cart?.items.filter((i) => !i.saved_for_later && i.available) ?? [];

  async function placeOrderAndPay() {
    if (!cart) return;
    setError(null);
    let current = order;
    if (!current) {
      // One logical checkout per cart state: the same key is reused on retry so the server replays the same order.
      const operation = `checkout:${cart.id}:${cart.total_kobo}`;
      setCreating(true);
      try {
        current = await createOrder(idempotencyKeyFor(operation), cart.total_kobo);
        settleIdempotencyKey(operation);
        sessionStorage.setItem(PENDING_ORDER, JSON.stringify(current));
        setOrder(current);
        void reload();
      } catch (e) {
        const err = e instanceof ApiError ? e : null;
        if (err && !err.outcomeUnknown) settleIdempotencyKey(operation);
        if (err?.code === "PRICE_CHANGED") void reload();
        if (err?.code === "ACCOUNT_NOT_VERIFIED") void refresh();
        setError(
          err?.outcomeUnknown
            ? "We couldn't confirm your order. Trying again is safe — it won't create a duplicate."
            : (err?.message ?? "We couldn't create your order. Please try again."),
        );
        return;
      } finally {
        setCreating(false);
      }
    }
    await pay(current);
  }

  function startOver() {
    sessionStorage.removeItem(PENDING_ORDER);
    setOrder(null);
  }

  if (loading && !cart && !order) {
    return (
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]" aria-busy="true">
        <Skeleton className="h-64 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (!order && !lines.length) {
    return (
      <EmptyState
        icon={ShoppingCart}
        title="Nothing to check out"
        description="Your cart has no items ready for checkout."
        action={
          <Button asChild>
            <Link href="/cart">Go to cart</Link>
          </Button>
        }
      />
    );
  }

  const items = order
    ? order.items.map((i) => ({ id: i.id, title: i.product_title_snapshot, price: i.unit_price_kobo, fileReady: i.file_version_id !== null }))
    : lines.map((i) => ({ id: i.id, title: i.title, price: i.unit_price_kobo, fileReady: i.file_ready }));
  const totals = order ?? cart!;
  const busy = creating || paying;
  const message = error ?? payError?.message;

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem] lg:items-start">
      <div className="space-y-6">
        <VerificationBanner />
        {order ? (
          <Alert tone="info" title={`Order ${order.order_reference} is awaiting payment`}>
            Complete payment to unlock your materials.{" "}
            <button type="button" onClick={startOver} className="font-medium underline underline-offset-4">
              Start a new checkout instead
            </button>
          </Alert>
        ) : null}

        <Card>
          <h2 className="border-b border-border px-5 py-4 text-base font-semibold text-navy-950">Materials ({items.length})</h2>
          <ul className="divide-y divide-border">
            {items.map((item) => (
              <li key={item.id} className="flex items-center gap-3 px-5 py-4">
                <FileText className="size-5 shrink-0 text-navy-700" aria-hidden />
                <span className="flex-1 text-sm text-navy-950">{item.title}{!item.fileReady ? <span className="block text-xs text-slate-600">PDF will be prepared after your order</span> : null}</span>
                <Price kobo={item.price} className="text-sm" />
              </li>
            ))}
          </ul>
        </Card>

        <Card className="p-5">
          <h2 className="text-base font-semibold text-navy-950">Delivery</h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">
            Materials are added to your library for <span className="font-medium text-navy-950">{user?.email}</span>. Each
            pack can be downloaded several times as a watermarked PDF. A receipt is issued automatically.
            Materials still being prepared will be available in your library when their PDFs are ready.
          </p>
        </Card>
      </div>

      <div className="lg:sticky lg:top-24">
        <OrderSummary subtotalKobo={totals.subtotal_kobo} discountKobo={totals.discount_kobo} totalKobo={totals.total_kobo}>
          <label className="mb-4 flex items-start gap-2.5 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={accepted}
              onChange={(e) => setAccepted(e.target.checked)}
              className="mt-0.5 size-4 shrink-0 accent-emerald-700"
            />
            <span>
              I agree to the{" "}
              <Link href="/legal/terms" className="font-medium text-emerald-800 underline underline-offset-4">
                terms
              </Link>{" "}
              and{" "}
              <Link href="/legal/refunds" className="font-medium text-emerald-800 underline underline-offset-4">
                refund policy
              </Link>
              .
            </span>
          </label>
          {message ? (
            <Alert tone="danger" icon={<CircleAlert aria-hidden />} className="mb-4" title="Payment not started">
              {message}
              {payError?.correlationId ? <span className="mt-1 block text-xs">Reference: {payError.correlationId}</span> : null}
            </Alert>
          ) : null}
          <Button size="lg" className="w-full" disabled={!accepted || unverified} loading={busy} onClick={placeOrderAndPay}>
            {busy ? "Opening Paystack…" : `Pay ${formatNaira(totals.total_kobo, { exact: true })}`}
          </Button>
        </OrderSummary>
      </div>
    </div>
  );
}
