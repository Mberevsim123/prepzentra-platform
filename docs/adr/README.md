# Architecture Decision Records

| # | Decision | Status |
|---|---|---|
| 0001 | Modular monolith on FastAPI, three tiers | Accepted |
| 0002 | Synchronous SQLAlchemy 2.x with psycopg 3 | Accepted |
| 0003 | Opaque server-side sessions instead of JWT | Accepted |
| 0004 | Money as integer kobo; UUID ids; UTC timestamps | Accepted |
| 0005 | Financial idempotency stored in PostgreSQL | Accepted |
| 0006 | Transactional outbox for all asynchronous work | Accepted |
| 0007 | Webhooks acknowledged after durable persistence; processing re-verifies with provider | Accepted |
| 0008 | Single-use downloads enforced at the application redemption layer | Accepted |
| 0009 | Append-only audit and immutable receipt snapshots enforced by database triggers | Accepted |
| 0010 | Provider adapters (payment, email, storage, scanning, AI) behind interfaces | Accepted |

---

## ADR-0001 Modular monolith
**Context.** Small team (Simon + AI collaborators), seven-week schedule, strong consistency needs in payments.
**Decision.** Single FastAPI deployable; modules with explicit ownership; Celery workers share the code base.
**Consequences.** Simple deployment and atomic financial transactions; module boundaries must be kept by review
and by the rule "call services, not other modules' repositories".

## ADR-0002 Synchronous SQLAlchemy
**Context.** Financial code relies on explicit transactions and `SELECT … FOR UPDATE`.
**Decision.** Use the synchronous ORM; FastAPI runs `def` endpoints in its thread pool.
**Consequences.** Easier reasoning about locks and tests; scale through more workers/replicas.
Throughput is bounded by the pool size (`DB_POOL_SIZE`), documented in the performance runbook.

## ADR-0003 Opaque sessions
**Decision.** 256-bit random tokens; only SHA-256 hashes stored; idle + absolute lifetimes; rotation on
login, MFA and privilege change; revocation on logout/password reset/suspension. Browsers use an
`HttpOnly; Secure; SameSite=Lax` cookie plus CSRF token + origin validation; non-browser clients may send
`Authorization: Bearer` (no ambient credentials → CSRF not applicable).

## ADR-0004 Money and identifiers
Integer minor units (`*_kobo`, `BigInteger`) with `CHECK (… >= 0)`; currency `NGN`; never floats.
UUIDv4 primary keys; `timestamptz` in UTC.

## ADR-0005 Idempotency in PostgreSQL
`financial_idempotency` with `UNIQUE(actor_id, operation, key)`; canonical request hash; states
`IN_PROGRESS → COMPLETED | ERROR`; stored response replayed. Redis is only used for rate limiting.
Retention ≥ 7 days; unresolved operations never expire.

## ADR-0006 Transactional outbox
Business change + event row in one transaction. Dispatcher claims rows with `FOR UPDATE SKIP LOCKED`,
at-least-once delivery, exponential back-off, `FAILED` after max attempts (visible in admin operations).
All consumers idempotent.

## ADR-0007 Webhook handling
Verify signature on the raw body → persist `webhook_events` (unique `(provider, event_key)`) + outbox row →
200. Worker verifies the transaction with Paystack's API before changing any financial state.
Browser redirects/callbacks are never proof of payment.

## ADR-0008 Downloads
Short-lived grant tokens (hash stored), quota reserved atomically with a conditional `UPDATE`, grant
redeemed once under row lock, file streamed by the API from private storage (no reusable presigned URL).

## ADR-0009 Immutability
Triggers: `audit_events` rejects UPDATE/DELETE; `receipts.receipt_snapshot`, `receipt_number`, `payment_id`
cannot be changed once written (generation metadata can be updated).

## ADR-0010 Adapters
`integrations/*` expose small interfaces with a real implementation and a deterministic fake used in
development and tests (`PAYMENT_PROVIDER=fake`, `EMAIL_PROVIDER=memory`, `STORAGE_BACKEND=local`).
