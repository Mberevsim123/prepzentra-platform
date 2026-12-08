# PrepZendra Backend — Architecture

PrepZendra is an educational resource marketplace, examination-preparation platform and recruitment
information portal for the Nigerian market. This document is the Sprint 0 architecture baseline
(plan v2.2) as implemented.

## 1. Style

* **Three-tier modular monolith.** One deployable FastAPI application (Tier 2), PostgreSQL + Redis +
  private S3-compatible storage (Tier 3). Tier 1 (Next.js) is out of scope until backend acceptance.
* **One process image, three roles:** `api` (uvicorn), `worker` (Celery worker draining the outbox),
  `scheduler` (Celery beat — reconciliation, scheduled publication, expiry, clean-up).

```
API consumer → CDN / WAF / TLS → FastAPI (middleware: correlation id, security headers, size limit)
  → security dependencies (session, CSRF/origin, permission, ownership, rate-limit, idempotency)
  → module services → repositories → PostgreSQL / Redis / object storage
External providers ← integrations/* adapters (Paystack, email, storage, malware scan, AI)
Outbox (PostgreSQL) → workers → receipts PDF, watermarking, scanning, email, reconciliation
```

## 2. Modules (`backend/app/modules/*`)

| Module | Owns tables | Notes |
|---|---|---|
| identity | users, roles, permissions, user_roles, role_permissions, sessions, verification_tokens, reset_tokens, mfa_factors, mfa_recovery_codes | Opaque sessions, Argon2id, TOTP MFA, step-up |
| catalogue | categories, institutions, employers, products, product_files, rights_records, previews | Publication requires clean file + approved rights |
| content | jobs, job_categories, pages, content_revisions | Draft → scheduled → published → expired |
| search | (reads catalogue/content tsvector columns) | PostgreSQL full-text + GIN |
| commerce | carts, cart_items, orders, order_items, discounts | Server-side pricing, immutable snapshots |
| payments | payments, refunds, financial_idempotency, webhook_events, reconciliation_cases | Paystack hosted checkout |
| receipts | receipts (+ `receipt_number_seq`) | Snapshot immutable (DB trigger) |
| fulfilment | entitlements, download_grants, download_events | Atomic quota, single-use grants, watermarking |
| notifications | notifications | Deduplicated transactional email |
| administration | — (orchestrates others through services) | Admin APIs |
| audit | audit_events | Append-only (DB trigger blocks UPDATE/DELETE) |
| operations | outbox_events, consent_records, support_requests | Health, outbox, data-protection requests |
| ai | — | Provider-independent adapter, feature-flagged, no financial authority |

Each module follows `router → service → repository/models`, with `policies.py` for access rules,
`schemas.py` for explicit request/response contracts and `events.py` for versioned domain events.
Modules call each other through service functions only; no module writes another module's tables
directly except inside the **financial transactional domain** (commerce + payments + receipts +
fulfilment entitlement creation), which shares one database transaction on payment confirmation, as
permitted by §2.4 of the plan.

## 3. Financial transaction flow (summary)

1. `POST /checkout` (idempotent) — authoritative prices, discount reservation, immutable order snapshot.
2. `POST /orders/{id}/payments` (idempotent) — order row locked, one active attempt enforced by a partial
   unique index, payment reference persisted **before** Paystack is called, lock released before the
   network call; timeouts → `UNKNOWN` → reconciliation.
3. `POST /webhooks/paystack` — raw-body HMAC-SHA512 verified in constant time, event persisted durably and
   de-duplicated, acknowledged, then processed by a worker which **re-verifies with Paystack**, checks
   amount/currency/reference/status, locks order + payment, allocates the payment, creates entitlements,
   the immutable receipt and outbox events in one transaction.
4. Workers render the receipt PDF, watermark purchased PDFs and send email. Failures never reverse payment.

See `docs/financial-integrity.md` for the full design.

## 4. Migration path
Notifications, PDF processing, search and AI are the first extraction candidates (they already talk to the
rest of the system through outbox events). Financial modules stay together (plan §31.3).
