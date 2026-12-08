# Financial Integrity, Idempotency, Payments, Receipts and Refunds

Covers plan §10–§13. Code: `backend/app/modules/{commerce,payments,receipts,fulfilment}`.

## 1. Guards on every financial endpoint

| Endpoint | Guard dependency | Extra domain policy |
|---|---|---|
| `POST /checkout` | `customer_financial("cart.manage_own")` + `Idempotency-Key` | cart row lock, product row locks, discount row lock |
| `POST /orders/{id}/payments` | `customer_financial("payments.create_own")` + key | order ownership (404 otherwise), order row lock, one active attempt |
| `POST /payments/{id}/retry` | same | reconcile first; never charge blindly after timeout |
| `POST /orders/{id}/cancel` | `customer_financial("orders.read_own")` + key | no in-flight payment |
| `POST /payments/{id}/refunds` | `staff_financial("refunds.create")` (MFA + step-up) + key | verified payment, locked refund reservation ≤ amount |
| `POST /admin/refunds` | `staff_financial("refunds.approve")` + key | maker-checker (approver ≠ requester) |
| `POST /admin/reconciliation/{id}/resolve` | `staff_financial("payments.reconcile")` + key | refunds created by resolution still need a second approver |
| `GET /orders/{id}`, `/payments/{id}`, `/receipts/{id}`, `/receipts/{id}/download` | read permission | owner or `*.read_all`; foreign IDs → 404 |

`customer_financial` = authenticated + verified + active + permission + per-user rate limit (+ CSRF/origin for cookie
sessions). Authentication always happens **before** the idempotency key is validated (§10.3 order).

## 2. Idempotency (`app/modules/payments/idempotency.py`)

1. Key must be a canonical UUID v4 → else `400 IDEMPOTENCY_KEY_REQUIRED`.
2. Canonical request hash = SHA-256 of `{operation, path params, body}` (sorted JSON).
3. Claim with `INSERT … ON CONFLICT DO NOTHING` on `UNIQUE(actor_id, operation, key)` in its own transaction.
4. Existing key: different hash → `409 IDEMPOTENCY_KEY_REUSED`; completed → stored response replayed with
   `Idempotent-Replayed: true`; in progress → `409 IDEMPOTENCY_IN_PROGRESS` + `Retry-After`.
5. Deterministic business errors (4xx) are stored and replayed; transient ones (5xx, `PAYMENT_IN_PROGRESS`, rate limits)
   mark the record `ERROR` so the same key can be retried; it is re-claimed atomically.
6. Retention 7 days (configurable, never below 7); only `COMPLETED` rows are purged. Permanent database constraints
   continue to protect after purge.

## 3. Payment lifecycle

```
CREATED → INITIALISING ──provider OK──▶ PENDING ──verified success──▶ SUCCEEDED ─▶ PARTIALLY_REFUNDED ─▶ REFUNDED
               │ timeout/5xx                │ failed/abandoned+expired
               ▼                            ▼
            UNKNOWN ──reconcile──▶ PENDING | SUCCEEDED | FAILED | EXPIRED
FAILED/EXPIRED ──late verified settlement──▶ SUCCEEDED (recorded; duplicate if order already paid)
```

* The reference (`PZP-YYMMDD-…`) is committed **before** Paystack is called; Paystack rejects duplicate references, which
  is the provider-side idempotency mechanism.
* No lock is held during the provider call (commit `INITIALISING`, call, re-lock, apply).
* An attempt whose checkout link never reached the customer (timeout, provider shows unpaid) is superseded with a fresh
  attempt; any surprise settlement is caught as `DUPLICATE_SETTLEMENT`.

## 4. Confirmation transaction (worker, after webhook or reconciliation)

Signature (HMAC-SHA512, raw body, constant-time) → durable `webhook_events` row + outbox row → `200` → worker
calls `GET /transaction/verify/:reference` → validates reference, amount, currency, status → locks order then
payment → `SUCCEEDED`, `allocated = true` (partial unique index) → order `PAID` → discount consumed → entitlements
(unique per order item) → receipt (sequence number, immutable snapshot) → outbox events → **one commit**.
Mismatched amount/currency → payment `UNKNOWN`, reconciliation case, no fulfilment.

## 5. Reconciliation (`run_reconciliation`, every 5 minutes)

* `UNKNOWN` payments and `PENDING/INITIALISING` older than 15 min are re-verified.
* Provider transaction list (last 48 h) catches missed webhooks, unknown references and extra settlements.
* Unpaid orders past their window are expired and their discount reservations released.
* `PROCESSING` refunds are re-checked with the provider.
* Every discrepancy opens a `reconciliation_cases` row (unique per kind+payment while open) and emails finance.

## 6. Refunds

Request (finance officer, step-up) reserves the amount under the payment row lock; approval by a **different**
officer; provider call outside locks; completion only after provider confirmation (webhook re-checked via
`GET /refund/:id`, or reconciliation). Payment/receipt are never modified — `refunds` rows are separate adjustment
records. Full refund revokes download access (configurable per refund). `REFUND_AUTO_APPROVAL_LIMIT_KOBO` (default 0)
can allow tiny refunds without a second approver once policy is agreed.

## 7. Receipts

Created only inside the verified-payment transaction; number `PZ-RCT-{YYYY}-{seq:06d}` from `receipt_number_seq`;
snapshot contains seller, buyer, references, items, discounts, total, currency, payment date and the tax note
("payment receipt, not a tax invoice" until VAT obligations are confirmed). PDF rendered by a worker in an isolated
process, stored privately at a deterministic key, SHA-256 recorded. Generation/email failure never affects payment.
