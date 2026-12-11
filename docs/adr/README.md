# Architecture Decision Records

| # | Decision | Status |
|---|---|---|
| 0001 | Modular monolith on FastAPI, three tiers | Accepted |
| 0002 | Synchronous SQLAlchemy 2.x with psycopg 3 | Superseded by 0011 |
| 0003 | Opaque server-side sessions instead of JWT | Accepted |
| 0004 | Money as integer kobo; UUID ids; UTC timestamps | Accepted |
| 0005 | Financial idempotency stored in PostgreSQL | Accepted |
| 0006 | Transactional outbox for all asynchronous work | Accepted |
| 0007 | Webhooks acknowledged after durable persistence; processing re-verifies with provider | Accepted |
| 0008 | Single-use downloads enforced at the application redemption layer | Accepted |
| 0009 | Append-only audit and immutable receipt snapshots enforced by database triggers | Accepted |
| 0010 | Provider adapters (payment, email, storage, scanning, AI) behind interfaces | Accepted |
| 0011 | Async I/O end to end (AsyncSession, async adapters); sync only where a library or CPU work requires it | Accepted |
| 0012 | Agents as a module: provider-neutral AI gateway, deterministic tool policy, durable task engine on the outbox | Accepted |

---

## ADR-0001 Modular monolith
**Context.** Small team (Simon + AI collaborators), seven-week schedule, strong consistency needs in payments.
**Decision.** Single FastAPI deployable; modules with explicit ownership; Celery workers share the code base.
**Consequences.** Simple deployment and atomic financial transactions; module boundaries must be kept by review
and by the rule "call services, not other modules' repositories".

## ADR-0002 Synchronous SQLAlchemy (superseded by ADR-0011)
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

## ADR-0011 Async I/O end to end
**Context.** ADR-0002 ran every endpoint in FastAPI's thread pool, so concurrency was capped by threads, and slow
providers (Paystack, email, ClamAV) each held a thread for the length of the call.
**Decision.** The request path is async: `AsyncSession` over psycopg 3 in async mode (`app/core/database.py`),
async repositories, services, outbox, handlers and dependencies, `redis.asyncio`, and `httpx.AsyncClient` /
asyncio streams in the adapters. Locking semantics are unchanged (`SELECT … FOR UPDATE`, `SKIP LOCKED`). Code
stays synchronous only where that is required, and is kept off the event loop:
* CPU-bound work runs in worker threads: Argon2 (`hash_password_async` / `verify_password_async`),
  PDF parsing, sanitising and watermarking (`run_isolated`, still in a resource-limited child process in
  deployed environments), and hashing large uploads.
* Libraries without an asyncio API run behind an async facade backed by worker threads: object storage
  (local files, boto3), via `AsyncStorage`.
* Alembic migrations and `seed_rbac` use a synchronous connection (Alembic is synchronous; the CLI calls
  `seed_rbac` through `run_sync`).
* Process entry points that are not async (Celery tasks, the CLI) call `run_job`, which runs one job on a fresh
  event loop and then disposes of pooled connections. The standalone runner uses one long-lived loop.

**Rules for new code.** Anything that touches the database, Redis or the network is `async def` and is awaited.
A function that only stages objects (`db.add`, e.g. `audit.record`) may stay synchronous. Relationships that are
read after loading must be eager (`lazy="selectin"`), because implicit lazy loads are errors under asyncio.
Never read attributes of ORM objects after `rollback()` (they are expired). Blocking or CPU-heavy calls go
through `anyio.to_thread.run_sync`.

**Consequences.** One process serves many concurrent requests while waiting on I/O. `DB_POOL_SIZE` still bounds
concurrent database work. Tests stay synchronous: `TestClient` drives the app, tests read state through a
synchronous test-only session (`tests/db.py`), and the app engine uses `DB_NULL_POOL=true` so no pooled
connection crosses event loops. Pytest turns "coroutine was never awaited" warnings into failures. Coverage
traces greenlets (`[tool.coverage.run] concurrency`).

## ADR-0012 Multi-agent system inside the monolith
**Context.** The owner wants goal-oriented agents (research, publishing, support, monitoring) using several AI providers
(Anthropic, OpenAI, Gemini, Groq) without weakening the existing security model.
**Decision.** A new `agents` module. A provider-neutral gateway (`app/integrations/ai`) uses the official `anthropic`
SDK for Claude and REST for the others, with fallback and circuit breakers. Tools are registered centrally, with risk
classes and required permissions. Access is decided by a deterministic policy (the intersection of user, agent, tool, task and system
rules), never by the model. Tasks are durable rows advanced by outbox events, so they survive restarts and pause for
human approval. Full design and threat model: `docs/agents.md`.
**Consequences.** Agents can only do what a permitted human could do through the same services, minus anything
the policy reserves for humans. Adding an agent or tool is data plus a registered function, not new architecture.

## ADR-0013 Railway first, portable containers
**Context.** The first hosting target is Railway; Azure or Google Cloud may follow. Railway's config-as-code file
(`railway.json`) is deprecated, and its default `*.up.railway.app` domains are separate sites for cookies.
**Decision.** Ship one backend image whose role is chosen by `SERVICE_ROLE` and a standalone Next.js image; configure
Railway in its dashboard (recorded in `docs/runbooks/deployment-railway.md`); deploy from GitHub Actions with
`railway up --ci` only after every CI gate passes, through a staging environment and an approval-protected
production environment. Migrations run in Railway's pre-deploy command so a failed migration stops the release.
The website and API use custom domains on one registrable domain.
**Consequences.** Moving to Azure Container Apps or Cloud Run reuses the same images, variables and CI; only the
final deploy step changes (`docs/runbooks/cloud-migration.md`).

## ADR-0014 Backups: 3-2-1 with point-in-time recovery and an encrypted off-site copy
**Context.** Orders, payments, receipts and audit events are financial records. Options were replication,
snapshots, or a 3-2-1 scheme.
**Decision.** Railway point-in-time recovery and scheduled volume backups (same provider, restore to the second),
plus a nightly `pg_dump` encrypted to an offline-held GPG public key and stored at a different provider with
object lock and tiered retention (14/60/400 days). CI proves the backup-restore path on every change; a weekly
workflow restores the real latest backup and verifies it. Replication is deferred: it improves availability but
copies mistakes instantly, so it is not a backup.
**Consequences.** RPO of seconds for ordinary incidents and 24 hours if the provider is lost; a stolen server cannot
read or delete backups; the dumps double as the path to another cloud.
