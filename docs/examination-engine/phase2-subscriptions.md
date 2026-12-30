# Phase 2: subscriptions

**Status:** built on branch `examination-practice`, awaiting owner approval. Backend only; candidate and staff screens come in phase 6.

## How a candidate subscribes

1. `GET /exam-subscription-plans` lists approved plans. `GET /me/exam-subscriptions/quote` shows the dates a purchase would give.
2. `POST /exam-subscriptions/checkout` creates an order. The server sets the price. A second click returns the same open order.
3. `POST /orders/{id}/payments` starts the Paystack payment, as for PDFs.
4. When Paystack confirms the payment to our server, one database transaction marks the order paid, issues the receipt and starts the subscription.

Returning from Paystack in the browser only asks the server to check with Paystack. It never starts a subscription by itself.

## Rules

| Situation | What happens |
| --- | --- |
| Renewing early | The new period starts when the current one ends |
| Buying a plan with exams the current one lacks | It starts immediately, and the two periods overlap. Unused days on the old plan are not credited |
| Renewing after a lapse | The new period starts now |
| Full refund that ends access | That period ends when the refund completes, and any waiting period moves forward |
| Partial refund, or a refund that keeps access | The period is unchanged |
| Payment arrives after the order expired, or the plan was archived | The candidate still gets the period they paid for |
| Wrong amount or currency | Nothing starts; a reconciliation case is opened |
| Period ends | Access stops at that moment. No background job is needed |

Renewal is a new purchase. Cards are never charged automatically. Discount codes do not apply to subscriptions.

Emails are sent when a subscription is confirmed, three days before it ends, and when it ends. The last two are skipped if another period carries on. Plans of three days or less get no reminder.

## Separation from PDF sales

A subscription order has no PDF items and creates no download rights. Practice access looks only at subscriptions. The staff actions that grant or remove PDF materials refuse subscription orders.

## Protection

- Trigger `exam_subscriptions_paid` refuses any subscription without its own verified, settled payment, and stops one being moved to another user, plan, order or payment.
- An order and a payment can each start only one subscription.
- Changes to one candidate's periods run one at a time, so two payments confirmed together cannot overlap.
- Staff can revoke a subscription with `subscriptions.plans.manage`. The super admin can also record an offline payment, as for PDFs.

## For later phases

- Phase 4 must call `subscriptions.access.has_access` on every practice request.
- The finance report's totals include subscriptions, but its best-seller and category lists cover PDFs only.

## Migration

`0046` adds `exam_subscription_orders` and `exam_subscriptions`. The downgrade stops if any subscription order exists.

## Tests

Phase 2 tests only: subscriptions, plans, commerce, payments, refunds, receipts, notifications, staff operations, the permission matrix, the API contract and concurrency. No live Paystack payment was made; the tests use the project's fake provider.
