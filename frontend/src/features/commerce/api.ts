/**
 * Commerce services: cart, checkout, payments, library and receipts.
 *
 * The frontend never decides prices, totals or payment outcomes. It sends the total it showed the customer
 * (`expected_total_kobo`) so the server can refuse if prices moved, and it shows whatever state the server reports.
 * Every financial call carries an idempotency key from `lib/idempotency`.
 */

import { apiRequest } from "@/lib/api/client";
import type { Cart, DownloadGrant, Entitlement, Order, Page, Payment, Receipt } from "@/lib/api/types";
import { config } from "@/lib/config";

// ---- cart
export const getCart = (): Promise<Cart> => apiRequest<Cart>("/cart");

export const addToCart = (productId: string): Promise<Cart> =>
  apiRequest<Cart>("/cart/items", { method: "POST", body: { product_id: productId } });

export const setSavedForLater = (item: { id: string; product_id: string }, saved: boolean): Promise<Cart> =>
  apiRequest<Cart>(`/cart/items/${item.id}`, { method: "PATCH", body: { saved_for_later: saved } });

export const removeFromCart = (item: { id: string; product_id: string }): Promise<Cart> =>
  apiRequest<Cart>(`/cart/items/${item.id}`, { method: "DELETE" });

/** The server validates the code and recomputes the discount; the UI only shows the returned totals. */
export const applyDiscount = (code: string): Promise<Cart> =>
  apiRequest<Cart>("/cart/discount", { method: "PUT", body: { code } });

export const removeDiscount = (): Promise<Cart> => apiRequest<Cart>("/cart/discount", { method: "DELETE" });

// ---- checkout & payment (idempotent)
export const createOrder = (idempotencyKey: string, expectedTotalKobo: number): Promise<Order> =>
  apiRequest<Order>("/checkout", { method: "POST", idempotencyKey, body: { expected_total_kobo: expectedTotalKobo } });

export const initialisePayment = (orderId: string, idempotencyKey: string): Promise<Payment> =>
  apiRequest<Payment>(`/orders/${orderId}/payments`, { method: "POST", idempotencyKey });

/** New attempt for a payment that FAILED/ABANDONED (same order, new Paystack reference). */
export const retryPayment = (paymentId: string, idempotencyKey: string): Promise<Payment> =>
  apiRequest<Payment>(`/payments/${paymentId}/retry`, { method: "POST", idempotencyKey });

export const cancelOrder = (orderId: string, idempotencyKey: string): Promise<Order> =>
  apiRequest<Order>(`/orders/${orderId}/cancel`, { method: "POST", idempotencyKey });

/**
 * Payment status after the Paystack redirect. The backend re-verifies server-to-server with Paystack
 * (`refresh=true`) while the payment is still open. If this tab doesn't know the payment id (e.g. the redirect
 * landed on another origin or a new tab), find it by reference first, then verify it the same way.
 */
export async function getPayment(paymentIdOrReference: { id?: string; reference: string }): Promise<Payment | null> {
  let id = paymentIdOrReference.id;
  if (!id) {
    const page = await apiRequest<Page<Payment>>("/me/payments", { query: { page_size: 20 } });
    const found = page.items.find((p) => p.reference === paymentIdOrReference.reference);
    if (!found) return null;
    if (found.status !== "PENDING" && found.status !== "UNKNOWN") return found;
    id = found.id;
  }
  return apiRequest<Payment>(`/payments/${id}`, { query: { refresh: true } });
}

export const getOrder = (orderId: string): Promise<Order | null> => apiRequest<Order>(`/orders/${orderId}`);

// ---- account
export const myOrders = async (): Promise<Order[]> =>
  (await apiRequest<Page<Order>>("/me/orders", { query: { page_size: 50 } })).items;

export const myEntitlements = async (): Promise<Entitlement[]> =>
  (await apiRequest<Page<Entitlement>>("/me/entitlements", { query: { page_size: 50 } })).items;

export const myPayments = async (): Promise<Payment[]> =>
  (await apiRequest<Page<Payment>>("/me/payments", { query: { page_size: 50 } })).items;

export const getReceipt = (receiptId: string): Promise<Receipt> => apiRequest<Receipt>(`/receipts/${receiptId}`);

export const myReceipts = async (): Promise<Receipt[]> =>
  (await apiRequest<Page<Receipt>>("/me/receipts", { query: { page_size: 50 } })).items;

export const issueDownload = (entitlementId: string): Promise<DownloadGrant> =>
  apiRequest<DownloadGrant>(`/entitlements/${entitlementId}/grants`, { method: "POST" });

/** Redeems a one-time grant. The token travels in the JSON body (never the URL); the PDF comes back as a blob. */
export async function redeemDownload(grant: DownloadGrant, filename: string): Promise<void> {
  const blob = await apiRequest<Blob>("/downloads/redeem", { method: "POST", body: { token: grant.token }, responseType: "blob" });
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function receiptDownloadUrl(receiptId: string): string {
  return `${config.apiBaseUrl}/receipts/${receiptId}/download`;
}

// ---- remembering which payment the Paystack redirect belongs to
const PAYMENT_KEY = "pz:payment:";

export function rememberPayment(payment: Payment): void {
  try {
    sessionStorage.setItem(PAYMENT_KEY + payment.reference, JSON.stringify({ id: payment.id, order_id: payment.order_id }));
  } catch {
    /* storage unavailable: the status page falls back to the payment list */
  }
}

export function recallPayment(reference: string): { id: string; order_id: string } | null {
  try {
    return JSON.parse(sessionStorage.getItem(PAYMENT_KEY + reference) ?? "null");
  } catch {
    return null;
  }
}
