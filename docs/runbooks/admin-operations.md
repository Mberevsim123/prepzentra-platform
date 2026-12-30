# Back-office operations

Every operational task is done through the admin API (`/api/v1/admin/...`). All of them require a privileged role,
an MFA-verified session and the permission shown. Actions marked **step-up** also need a fresh MFA code
(`POST /auth/mfa/step-up`). Every write is recorded in the audit trail (`GET /admin/audit`).

Start each day at **`GET /admin/dashboard`**. It shows the work queues for your role only.

## Materials (editor / publisher)

| Task | Endpoint | Permission |
|---|---|---|
| See what is waiting for review | `GET /admin/review-queue` | products.read |
| Create / edit a product, upload a file | `POST /admin/products`, `PATCH /admin/products/{id}`, `POST /admin/files/uploads` | products.create / update |
| Read a file's content before approving | `GET /admin/files/{id}/content` (sanitised copy only) | products.read |
| Approve / reject a file version | `POST /admin/files/{id}/publish` · `POST /admin/files/{id}/reject` | products.publish |
| Re-run a file that failed processing | `POST /admin/files/{id}/rescan` (scanner errors only, never infected files) | products.update |
| Rights evidence: submit / review / revoke | `POST /admin/products/{id}/rights` · `POST /admin/rights/{id}/review` | products.update / publish |
| Previews: create, approve, withdraw, list | `POST /admin/products/{id}/previews` · `.../approve` · `.../withdraw` · `GET /admin/products/{id}/previews` | products.update / publish / read |
| Cover image | `PUT` / `DELETE /admin/products/{id}/image` | products.update |
| Publish / archive / restore a product | `POST /admin/products/{id}/publish` · `/archive` · `/restore` | products.publish |
| Categories, institutions, employers | `/admin/categories`, `/admin/institutions`, `/admin/employers` | catalogue.manage |
| Jobs, job categories, pages | `/admin/jobs`, `/admin/job-categories`, `/admin/pages` | jobs.* / pages.* |

Paid orders awaiting a PDF appear under **Entitlements → Awaiting PDF → Yes**, or via
`GET /admin/entitlements?awaiting_file=true&status=ACTIVE` (requires `entitlements.read`). Prepare and upload the
material, then publish the clean file through the normal review process. The system assigns that file to waiting
purchases and prepares their downloads automatically. Do not regenerate a watermark until a file is published.

## Payments and finance (finance officer)

| Situation | What to do |
|---|---|
| "I paid for exam practice but can't use it" | `GET /admin/exam-subscriptions?user_id=…` shows each period. If the payment is missing, verify it as in the next row; that also starts the subscription. | orders.read_all |
| End exam access without a refund | `POST /admin/exam-subscriptions/{id}/revoke` (**step-up**). To return the money too, refund the payment instead. | subscriptions.plans.manage |
| "I paid but got nothing" | `GET /admin/payments?user_id=…` → `POST /admin/payments/{id}/verify`. This asks Paystack directly; if the charge succeeded, the order is fulfilled. It can never mark an unpaid order as paid. |
| Investigate a payment | `GET /admin/payments/{id}`: payment, refunds, reconciliation cases and the provider's webhook events together. |
| Webhook was ignored (e.g. arrived early) | `GET /admin/webhooks?status=IGNORED` → `POST /admin/webhooks/{id}/reprocess`. This is safe to repeat: processing always re-verifies with Paystack. |
| Refund | `POST /payments/{id}/refunds` (**step-up**). A different officer approves it with `POST /admin/refunds` (**step-up**, maker-checker enforced by the database). Check status with `GET /admin/refunds/{id}`, re-check with Paystack using `POST /admin/refunds/{id}/sync`. |
| Discrepancy (amount mismatch, duplicate charge, unknown reference) | `GET /admin/reconciliation` → `GET /admin/reconciliation/{id}` → `POST /admin/reconciliation/{id}/resolve` (**step-up**). Actions: RECHECK, REFUND_PAYMENT, MARK_RESOLVED. |
| Run reconciliation now | `POST /admin/reconciliation/run` |
| Cancel an unpaid order | `POST /admin/orders/{id}/cancel` (orders.manage). Paid orders are reversed with a refund, never cancelled. |
| Receipts | `GET /admin/receipts`, re-render a PDF with `POST /admin/receipts/{id}/regenerate` (number and amounts never change) |
| Discount codes | `/admin/discounts` |
| Reports | `GET /admin/reports?days=30` |

## Customers and support (support officer / administrator)

| Task | Endpoint | Permission |
|---|---|---|
| Find a customer | `GET /admin/customers?q=` | users.read |
| Everything about a customer on one screen | `GET /admin/users/{id}/overview` (only the sections your role may see) | users.read |
| Support queue, detail, assign, resolve | `GET /admin/support/requests` · `GET .../{id}` · `POST .../{id}/assign` · `PATCH .../{id}` | support.manage |
| "My download doesn't work / ran out" | `GET /admin/entitlements?user_id=…` → `POST /admin/entitlements/{id}/regenerate` or `/extra-downloads` | entitlements.read / manage |
| Revoke / restore access | `POST /admin/entitlements/{id}/status` | entitlements.manage |
| "I never got the e-mail" | `GET /admin/notifications?user_id=…` (delivery log) → resend verification or password reset below | notifications.read |
| Locked out | `POST /admin/users/{id}/unlock` | users.security |
| Forgotten password | `POST /admin/users/{id}/password-reset` (e-mails a link; staff never see passwords) | users.security |
| Verification e-mail expired | `POST /admin/users/{id}/verification/resend` | users.manage |
| Lost authenticator (MFA) | `POST /admin/users/{id}/mfa/reset` (**step-up**, signs the user out everywhere) | users.security |
| Suspend / reactivate, sign out everywhere | `POST /admin/users/{id}/status` · `/sessions/revoke` | users.manage |
| Roles | `POST /admin/users/{id}/roles` (**step-up**) | roles.assign (super admin only) |

## Data-protection requests (administrator)

* **Access request:** `GET /admin/users/{id}/data-export` (**step-up**). This is recorded as a staff export.
* **Erasure request:** `POST /admin/users/{id}/erase` with `{"reason", "support_request_id", "confirm": true}`
  (**step-up**). This removes personal data from the account, the e-mail delivery log, support tickets and practice history in a
  single transaction, and closes the deletion ticket. Orders, payments, refunds, receipts, consent records and
  the audit trail are retained as statutory records. Staff accounts must lose their staff roles first.

## Operations (administrator)

| Task | Endpoint |
|---|---|
| Background event queue | `GET /admin/operations/events?status=FAILED` → `POST /admin/operations/events/{id}/retry` |
| Queue counts | `GET /admin/operations/summary` |
| Audit trail (audit reader) | `GET /admin/audit?action=&actor_id=&resource_type=&resource_id=` |
| Download events (audit reader) | `GET /admin/downloads/events` |

By design, administrators have **no** financial permissions; finance tasks need a finance officer.
