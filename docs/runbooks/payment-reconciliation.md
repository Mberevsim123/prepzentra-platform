# Payment Reconciliation and Refund Operations

Alerts arrive at `FINANCE_ALERT_EMAIL` and appear in `GET /api/v1/admin/reconciliation`. All actions below need the
`finance_officer` role, an MFA-verified session and a step-up (`POST /auth/mfa/step-up`).

| Case kind | Meaning | Action |
|---|---|---|
| `AMOUNT_MISMATCH` / `CURRENCY_MISMATCH` | Provider record differs from our payment | Investigate on the Paystack dashboard. If the customer was charged, `REFUND_PAYMENT` (a second officer approves) |
| `DUPLICATE_SETTLEMENT` | A second successful charge for an already-paid order | `REFUND_PAYMENT` — refunds the unallocated duplicate; access is not revoked |
| `UNKNOWN_REFERENCE` | Paystack settlement with no local payment | Check whether it belongs to another integration; otherwise refund from the Paystack dashboard; `MARK_RESOLVED` with notes |
| `REFUND_FAILED` | Provider rejected an approved refund | Fix the cause (e.g. already reversed) and raise a new refund, or `MARK_RESOLVED` |
| `REFUND_OUTCOME_UNKNOWN` | Refund call timed out | Check the Paystack dashboard; if a refund exists, record its ID via support tooling, else create a new refund |

Resolution: `POST /api/v1/admin/reconciliation/{id}/resolve` with `Idempotency-Key`, body
`{"action": "MARK_RESOLVED" | "REFUND_PAYMENT" | "RECHECK", "note": "…"}`.

## Stuck payments
* `UNKNOWN` or `PENDING` older than 15 min are re-verified automatically every 5 min. Manual trigger:
  `POST /api/v1/admin/reconciliation/run` or `python -m app.cli reconcile`.
* Never ask a customer to "pay again" while an attempt is `UNKNOWN`; `POST /payments/{id}/retry` verifies first.

## Refunds
The super admin may do both steps alone (owner's decision, 2026-12-31); the audit log marks it `own_request`.
1. Officer A: `POST /api/v1/payments/{payment_id}/refunds` `{"amount_kobo": optional, "reason": "...", "revoke_access": true}`.
2. Officer B: `POST /api/v1/admin/refunds` `{"refund_id": "...", "decision": "APPROVE" | "REJECT"}`.
3. Status becomes `COMPLETED` only after Paystack confirms (webhook re-verified or reconciliation).
