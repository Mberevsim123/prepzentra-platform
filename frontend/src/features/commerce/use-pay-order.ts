"use client";

import * as React from "react";
import { ApiError } from "@/lib/api/client";
import type { Order, Payment } from "@/lib/api/types";
import { idempotencyKeyFor } from "@/lib/idempotency";
import { initialisePayment, rememberPayment, retryPayment } from "./api";

/** Only follow redirects to Paystack's hosted checkout (never an arbitrary URL from a response). */
function safeRedirect(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && (parsed.hostname === "checkout.paystack.com" || parsed.hostname.endsWith(".paystack.com")))
      return parsed.toString();
  } catch {
    /* fall through */
  }
  return null;
}

export type PayError = { message: string; retryable: boolean; correlationId?: string };

/**
 * Starts (or resumes) the Paystack payment for an order and redirects to the hosted checkout.
 * The idempotency key is scoped to the order, so a retry after a network failure replays the same payment attempt
 * instead of creating a second one. The key is only settled on the status page once the outcome is final.
 */
export function usePayOrder() {
  const [paying, setPaying] = React.useState(false);
  const [error, setError] = React.useState<PayError | null>(null);

  const start = React.useCallback(async (begin: () => Promise<Payment>) => {
    setPaying(true);
    setError(null);
    try {
      const payment = await begin();
      rememberPayment(payment);
      const target = payment.authorization_url ? safeRedirect(payment.authorization_url) : null;
      if (!target) throw new ApiError(502, "BAD_REDIRECT", "We couldn't open the payment page. Please try again.");
      window.location.assign(target);
      // Keep the button in its busy state while the browser navigates away.
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      setError({
        message: err?.outcomeUnknown
          ? "We couldn't confirm whether the payment started. Trying again is safe — you won't be charged twice."
          : (err?.message ?? "Something went wrong starting your payment. Please try again."),
        retryable: !err || err.outcomeUnknown || err.status === 429,
        correlationId: err?.correlationId,
      });
      setPaying(false);
    }
  }, []);

  const pay = React.useCallback(
    (order: Pick<Order, "id">) => start(() => initialisePayment(order.id, idempotencyKeyFor(`payment:${order.id}`))),
    [start],
  );
  /** New attempt after a FAILED/ABANDONED payment; keyed to the failed payment so a double click can't create two. */
  const retry = React.useCallback(
    (failed: Pick<Payment, "id">) => start(() => retryPayment(failed.id, idempotencyKeyFor(`retry:${failed.id}`))),
    [start],
  );

  return { pay, retry, paying, error };
}
