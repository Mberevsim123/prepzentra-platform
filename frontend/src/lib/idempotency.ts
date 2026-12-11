/**
 * Financial idempotency keys (backend plan §10).
 *
 * A key identifies ONE logical operation ("pay for order X"), not one HTTP request. If the network drops or the
 * backend answers with an unknown outcome, the retry must reuse the same key so the server can replay the stored
 * result instead of charging twice. Keys therefore live in sessionStorage (survive reloads and the Paystack
 * redirect, scoped to the tab) and are only discarded once the operation reached a final outcome.
 */

const PREFIX = "pz:idem:";

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null; // storage disabled (privacy mode): fall back to an in-memory key for this page view
  }
}

const memory = new Map<string, string>();

/** The key for `operation` (e.g. `payment:<orderId>`), created once and reused until `settleIdempotencyKey`. */
export function idempotencyKeyFor(operation: string): string {
  const name = PREFIX + operation;
  const store = storage();
  const existing = store?.getItem(name) ?? memory.get(name);
  if (existing) return existing;
  const key = crypto.randomUUID(); // canonical UUID v4, as the backend requires
  store?.setItem(name, key);
  memory.set(name, key);
  return key;
}

/** Forget the key after a FINAL outcome (success or a definite rejection) so a new attempt gets a new key. */
export function settleIdempotencyKey(operation: string): void {
  const name = PREFIX + operation;
  storage()?.removeItem(name);
  memory.delete(name);
}
