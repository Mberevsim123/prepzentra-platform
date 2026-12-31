# Phase 0 task 4: examination architecture validation

**Status: design review submitted; decisions proposed, not approved or implemented.** Assessment date 2026-12-21; code baseline `9ebd7bc` plus uncommitted Phase 0 documents. This validates a proposed design against inspected repository code and known requirements. It is not a security audit, migration rehearsal, proof of scalability, provider certification or approval to begin implementation. The outstanding [research and rights gaps](research-coverage.md) and [threat model release gates](threat-model.md) remain open.

## Acceptance criteria and limits

The design review must trace proposed components and business flows to existing code and explicit threat controls; compare viable alternatives; identify database/API, transaction, migration, worker and rollback consequences; and list measurable tests and decisions that block implementation. The architecture cannot be considered fully accepted until these decisions have an owner and approval and implementation-specific tests succeed. Targeted evidence from the current system does not validate the future design.

## Current constraints verified in source

- [Order and cart lines](../../backend/app/modules/commerce/models.py) require `product_id`; order lines are unique by `(order_id, product_id)`. [Checkout](../../backend/app/modules/commerce/service.py) locks products, computes server-side prices and discounts, checks existing PDF ownership and snapshots product details. Reusing a normal product as a recurring purchase without changing that ownership check can prevent renewals.
- [Payment confirmation and refunds](../../backend/app/modules/payments/service.py) lock order then payment, create PDF entitlements for all order items and issue a receipt in one commit. Full-refund processing currently revokes order PDF entitlements; partial-refund allocation to benefits is not defined. The same module has a manual offline settlement path and separate no-charge PDF grant path. A subscription cannot simply enter these paths without type-aware routing, explicit policy and regression tests.
- [Receipt snapshots](../../backend/app/modules/receipts/service.py) read product-named item fields. [Commerce schemas](../../backend/app/modules/commerce/schemas.py) expose product identifiers. Typed subscription lines therefore affect API compatibility, reporting, receipts, admin screens, refunds, discount handling and exports, not just a database column.
- [PDF fulfilment](../../backend/app/modules/fulfilment/models.py) has file and download semantics and a unique order-item entitlement. A separate exam access record is required; changing a PDF grant cannot itself create subscription access.
- [Model registry](../../backend/app/models.py) and [Alembic environment](../../backend/alembic/env.py) require imported models for migration metadata. Database upgrades must leave old workers/API instances safe during a rolling deployment; the deployed migration process is not verified here.
- [Agent policy](../../backend/app/modules/agents/policy.py) and [outbox](../../backend/app/events/outbox.py) provide starting points but do not establish dedicated generation queues, academic review, answer secrecy or separate worker capacity.

## Options and recommended direction

### D1: Sale representation — proposed, owner decision required

| Option | Benefits | Costs / risks |
| --- | --- | --- |
| A. Treat a subscription plan as an ordinary PDF product | Small initial surface, reuse cart line structure | Misrepresents plan as file, conflicts with owned-product checks and renewal, and risks generating PDF entitlements and invoking file/admin paths. **Reject as-is.** |
| B. Extend order/cart lines with an explicit typed subject and immutable plan snapshot | One payment/receipt ledger and a clear benefit discriminator; can support mixed orders later | Requires backwards-compatible constraints, schema/API/admin/receipt/report changes and type-aware all-path dispatch. Design and migration work are substantial. **Recommended for investigation.** |
| C. Separate subscription order/payment ledger | Isolates PDF order shape | Duplicates payment, receipts, reconciliation, reporting and compliance responsibilities or requires a new general payment abstraction. Not preferred without a demonstrated need. |

Recommend an explicit sale-kind discriminator (`DIGITAL_PRODUCT`, `EXAM_SUBSCRIPTION`) and a typed reference with validated exclusivity, retaining historical product rows and snapshots. This is conceptual: nullability, unique indexes, line representation and migration order must be prototyped and approved in the actual implementation task. A product-shaped plan record alone is not sufficient. For an initial rollout, a separate subscription checkout with **one subscription line and no mixed carts** is a risk-reduction candidate, subject to product approval; it is not a stated product decision. Discounts, tax presentation and mixed-cart timing remain open.

### D2: Subscription entitlement — proposed

Model administrative **plan/version** (price, currency, duration, scope and status) separately from purchased immutable plan snapshots, paid **subscription periods**, and exam-access scope. Associate an entitlement period with the paid order line and user; use database constraints to prevent a second activation for the same line. The exact identity, overlap constraint, applicable scope, renewal ordering, receipt references and cancellation/refund semantics remain open. A future access check must load the current account status, owner, entitlement status, time window and requested exam scope on every protected operation. Access validity is not equivalent to payment state, and the existing PDF entitlement table is not a substitute.

Renewal policy requires a concrete answer before coding: immediate versus append-after-expiry, overlapping scopes, plan changes, refunds, cancelled pending purchases, late settlements, timezone and whether already-paid time can be revoked. A naïve check-then-insert is unsafe for simultaneous renewals; use a clearly defined locking/uniqueness strategy, then race-test with separate connections. Do not infer a locked row exists for a first subscription; a stable lock target or equivalent concurrency strategy is required.

### D3: Settlement and reversals — proposed

Preserve server-side Paystack verification and existing idempotency/duplicate-allocation rules. Before enabling a new item kind, all applicable paths—checkout, payment initiation, webhook, reconciliation, manual order completion, no-charge access grants, refund completion, receipts, administration and export—must explicitly recognise it. Under the current requirement, a browser callback or manual offline pseudo-provider cannot activate a paid subscription; any change to this rule requires an explicitly approved policy. Do not alter existing PDF-only administrative flows merely to introduce the new benefit.

Recommended transaction boundary for a verified subscription sale: lock the relevant order, payment and stable subscription concurrency key in a documented consistent order; validate provider reference, amount, currency, allocation, purchaser and immutable plan snapshot; atomically write payment allocation, order status, one entitlement period, receipt, audit and outbox events; commit before dispatching notifications. Provider calls remain outside DB locks. This is a proposed invariant, not an implementation plan for mixing a new commit into an existing service; implementation must account for late/duplicate settlements, provider failures and existing lock ordering.

Completed refunds must use an approved line allocation and benefit-revocation policy and retain historical records. Until partial/mixed refund semantics are defined and tested, do not offer mixed subscriptions or claim automatic partial revocation. Payment succeeded, subscription active, subscription expired, and refunded are distinct facts. Manual financial adjustments, provider chargebacks and reconciliation remain unresolved product/finance decisions.

## Proposed module boundaries and data ownership

| Proposed module | Owns / exposes | Reuses | Open design work |
| --- | --- | --- | --- |
| Academic catalogue | Country, exam body/type, institution/programme, subjects, topics, syllabus and sourced admission-rule versions | Catalogue institution identifiers only where verified and explicitly mapped | Jurisdiction, effective periods, source rights, accuracy and moderation; no hardcoded admissions claims. |
| Question bank / validation | Question versions, choices, correct-answer reference, explanation, source, rights, review, publication/withdrawal status | Audit, storage and AI provider gateway | Independent review, four distinct options, historical licence, diagram/passages, semantic duplicate methods and version history. |
| Subscription | Plan versions, immutable purchased scope, user periods, entitlement status and history | Users, orders, payments, receipts, outbox | Activation/refund semantics, constraints, exact business-time rules, permissions. |
| Practice | Session, served-question version and shuffled option mapping, submission, result | Identity, subscription access, published question bank | Owned resources, transaction/idempotency, no pre-answer keys, resumption and future timed mode. |
| Learning analytics | Attempt-derived, versioned aggregates with explicit retention | Practice history | Data minimisation, bias, validated algorithms, consent/lawful basis and deletion. |
| Examination generation / validation | Durable jobs, bounded workers and reviewed drafts | Agent policy, AI gateway, audit and outbox primitives | Dedicated capacity and budget, provider data sharing, untrusted sources, independent review and protection against financial tool access. |

All access decisions remain deterministic application/database policy. AI suggestions cannot create financial records, activate access or publish questions. Correct answers and explanations belong in protected server-side storage, never initial public question payloads, logs or cross-user caches. Store the actual version and option mapping per attempt so retries and later revisions do not rewrite history. Ensure support for maths and media without allowing active content or unbounded remote fetching.

## Proposed API and security contracts

Keep the existing `/api/v1` registry and design explicit schemas; proposed routes are **not implemented or final**:

- Public authenticated discovery: exam bodies, available subjects, validated plan offers and source-versioned programme information.
- Verified customer: subscription checkout with a server-selected plan version and idempotency key; own subscription periods/history; start/resume own session; retrieve one question without answers; submit one selected opaque option with idempotent semantics; read permitted feedback/results and report a question.
- Restricted staff: plan management, question draft/review/withdrawal and auditable financial operations, each with dedicated permissions, MFA/step-up and separation of duties as approved. The current super-admin MFA exemption conflicts with an unconditional MFA requirement and must be resolved before release.

Contracts must define ownership behaviour, `401`/`403`/`404` decisions, expired-entitlement errors, invalid state, repeated/competing submissions and out-of-stock questions; ensure CSRF/origin controls for browser mutations, rate limits, anti-enumeration, safe cache policy and no answer leaks in SSR/RSC or error payloads. Formal OpenAPI contracts and version compatibility are later implementation deliverables.

## Reliability, migration and rollout proposals

- **Queues:** persist generation/validation jobs in PostgreSQL with idempotency and bounded leases. Isolate AI concurrency and budgets from payment/receipt and notification workers. Redis may coordinate or cache but is not the ledger. Retry with bounded backoff and jitter, capacity limits, poison-job handling and worker-loss recovery. Prove claims against the deployed runner/broker; existing outbox alone is not proof.
- **Expand first:** add new nullable/additive schema and versioned enums/checks compatible with existing rows; classify existing order lines deterministically as PDF; add forward/backfill validation without modifying immutable receipts; test pre/post-upgrade old records. Preserve old APIs until consumers are migrated. Exact SQL and lock strategy are deferred and must be reviewed against the live PostgreSQL version and data size.
- **Deploy safely:** deploy compatible readers and feature-off writers before enabling typed subscription creation. An older instance that treats every line as a PDF must not encounter a subscription line; enforce release ordering and drain/upgrade all old instances before feature enablement. Validate migration, web/worker/API version compatibility and rollback in an isolated production-shaped environment.
- **Rollback:** disable subscription purchase and new job production first; keep existing paid access/receipts and historical schema readable. Use a forward-fix or compatible older release, not destructive downgrade of paid records. Decide how to honour access and reconcile in-flight verified payments before any rollback. Restore only using separately rehearsed backup procedures.
- **Performance:** indexed scoped queries and bounded candidate selection are hypotheses. Define dataset sizes, concurrency, latency, fairness and cost thresholds before benchmarking; avoid `ORDER BY random()` over a full question bank. Do not state throughput or complexity guarantees before measuring the proposed query and workload.

## Architecture acceptance tests — planned, not run

1. Migrate legacy product-only fixtures forward; old receipts, pending-file orders, entitlements, reports and API clients retain their meaning. Verify rolling-version safety and a non-destructive rollback with already-paid subscription fixtures.
2. Customer and plan validation rejects stale prices and scope changes; one verified payment yields one immutable subscription period and one receipt. Forged callbacks, amount/currency mismatch, duplicate or late events and cross-user access cannot create an extra benefit.
3. With independent PostgreSQL connections, race the same checkout, payment confirmations and multiple renewals; assert one allocation/receipt per order, no duplicate period per line, and an explicitly approved outcome for overlapping renewals. Inject failures before/after commit, webhook replay and provider timeout.
4. Test PDF-only, subscription-only and any subsequently approved mixed/refund cases—including manual settlement and admin grant/revoke paths—so no PDF purchase creates exam access and no subscription creates a PDF entitlement.
5. Assert initial question payloads, HTML/RSC, caches, logs and error responses never include answer keys or explanations. Simultaneous/replayed answer submissions update score once and cannot mutate prior version history; revoked/expired/foreign access is denied.
6. Crash workers and disable Redis/AI provider: already-published questions remain usable subject to access; financial processing remains isolated; duplicate job processing has one durable effect and failed jobs are observable. Use explicit acceptable downtime and recovery thresholds agreed by owners.
7. Verify staff permission matrix and MFA exception policy, audit events, prompt-injection/unsafe file tests, source-rights publication gates, student privacy/retention review and accessibility against the approved requirements. No release with unresolved critical/high findings.

## Findings and decisions awaiting review

The typed sale model is feasible as a direction but has not been proven compatible by code or a migration. Approval is needed for: line representation and initial cart scope; plan and renewal policies; refund/chargeback and offline/complimentary access; staff MFA exemption and break-glass controls; privacy/age/provider data; licensing and academic provenance; and measurable reliability/performance budgets. Research, legal and academic owners must resolve their gates before historical material or admission advice is published.

No runtime code or schema is introduced by this task. The [validation record](testing.md) contains the actual checks run; prior test results only support the existing implementation. After review, the next roadmap phase is Phase 1, but it must be broken into one independently approved academic-catalogue solution with its own acceptance tests and migration plan.
