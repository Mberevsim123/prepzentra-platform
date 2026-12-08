# Backend Acceptance Report — PrepZendra v1.0.0 (release candidate)

**Date:** 2026-12-08 · **Plan:** Backend Implementation & Agile Development Plan v2.2 · **Approver:** Simon (pending)

## Sprint outcomes

| Sprint | Result | Evidence |
|---|---|---|
| 0 Architecture & foundation | Done | `docs/architecture.md`, `docs/adr/`, `docs/api/standards.md`, `docs/security/threat-model.md`, `docs/coding-standards.md`, `docs/backlog.md`, locked `requirements.lock` |
| 1 Infrastructure, database, identity | Done | migration 0001; `tests/integration/test_identity.py`, `tests/security/test_auth_security.py`, `tests/unit/test_security_primitives.py` |
| 2 Catalogue, content, recruitment | Done | migration 0002; `tests/integration/test_catalogue_content.py` |
| 3 Commerce, payments, financial integrity | Done | migration 0003; `tests/integration/test_commerce_payments.py`, `tests/concurrency/test_financial_concurrency.py` |
| 4 Fulfilment, receipts, notifications | Done | `tests/integration/test_fulfilment_notifications.py` |
| 5 Hardening & QA | Done | `tests/security/*`, `tests/contract/*`, `tests/integration/test_failure_injection.py`, `tests/performance/*`, bandit, pip-audit |
| 6 Deployment readiness | Done (see open items) | Dockerfile, compose, CI/CD workflows, runbooks, staging rehearsal below |

## Automated test results (final run)

* **156 tests passed, 0 failed** on real PostgreSQL 16 + Redis (unit 15 · integration 89 · security 38 ·
  concurrency 7 · contract 5 · performance 2). Line coverage **87 %** (CI gate 80 %).
* Mandatory financial concurrency scenarios (plan §20.4) — all pass on PostgreSQL with 8–10 parallel threads:
  same-key checkout → one order; different keys → one order; concurrent payment init → one active intention and a
  single provider call; concurrent confirmations → one allocation, one receipt, one entitlement per item; concurrent
  refunds → limit preserved; concurrent approvals → one provider refund; capped discount → one redemption;
  concurrent download grants → quota exact.
* Failure injection (plan §20.5) — success-then-timeout reconciled; crash before commit leaves no partial state and
  recovers; out-of-order provider events; worker death mid-event reclaimed; DB outage → 503 without leaking details;
  Redis outage → rate limits fail open, readiness 503; email outage and storage outage never reverse payments.
* Permission matrix — every one of the 126 operations is classified; anonymous → 401 on all protected routes,
  customer → 403 on all 66 admin routes, each staff role matches its permission set; administrator has no financial
  authority.
* Static analysis: `ruff` clean; `bandit -ll` no medium/high findings; `pip-audit --strict` no known vulnerabilities
  (pypdf upgraded 6.17.0 → 7.3.1 during Sprint 5 to clear 25 advisories).

## Staging rehearsal (Sprint 6)

Separate processes: API (uvicorn, 2 workers, `APP_ENV=staging`), background worker (`app.workers.runner`), and a
Paystack-compatible sandbox driven through the **real `PaystackProvider` HTTP adapter**; PDF work in isolated,
resource-limited child processes.

* Fresh database → `alembic upgrade head` → `app.cli seed` → accounts via `app.cli create-user`.
* `infra/smoke_test.sh` — passed.
* `scripts/e2e_acceptance.py` — **22/22 acceptance checks passed** (MFA enrolment, upload → scan → sanitise,
  rights approval, publication, recruitment search, idempotent checkout, payment initialisation, callback not
  trusted, signed webhook, server-side verification, receipt PDF, watermarked single-use download, maker-checker
  refund, provider-confirmed refund, access revocation, finance report). No ERROR log lines in API or worker.
* Backup restoration drill — `infra/backup/verify_restore.sh`: dump → checksum → restore into scratch DB → row counts,
  allocated payment totals, receipts, audit events, receipt sequence and immutability triggers identical:
  **RESTORE VERIFIED**.
* Rollback rehearsal — downgrade 0003 → 0002 → head on the restored copy, drift check clean, restore re-verified.

## Release gate (plan §30)

| Condition | Status |
|---|---|
| Authentication & authorisation operational; role/permission policies tested | ✅ |
| Database migrations validated (up/down/up, drift check) | ✅ |
| Catalogue and recruitment APIs operational | ✅ |
| Cart and checkout tested | ✅ |
| Payment gateway sandbox integration validated | ✅ (Paystack-compatible sandbox; Paystack test-mode run pending merchant onboarding) |
| Financial idempotency and endpoint guards enforced | ✅ |
| Duplicate transaction scenarios tested | ✅ |
| Reconciliation, receipt issuance, secure delivery, email processing operational | ✅ |
| Audit records generated; monitoring and logging operational | ✅ (alert wiring to the chosen monitoring vendor at infrastructure setup) |
| Backup restoration demonstrated | ✅ |
| Security testing completed; blocking vulnerabilities resolved | ✅ automated; ⏳ authorised external penetration test |
| OpenAPI documentation complete | ✅ `docs/api/openapi.json`, Swagger at `/docs` (non-production) |
| Simon approves the release candidate | ⏳ |

## Open items before production (plan §34)

1. Paystack merchant onboarding; run `e2e_acceptance.py` against Paystack **test mode** with a test card.
2. Authorised penetration test by an independent tester; container image scan (CI `image` job) on the build host
   — the Docker daemon was not available in the build sandbox, so the image build is verified in CI.
3. Approve RPO/RTO, retention periods, download limit, refund auto-approval threshold, receipt numbering, VAT/tax
   treatment and seller legal details; confirm NDPA obligations with counsel.
4. Provision infrastructure (managed PostgreSQL with PITR, Redis, private S3 bucket with versioning, ClamAV, email
   provider, CDN/WAF), secrets, monitoring alerts, least-privilege DB roles (`docs/runbooks/secrets.md`).
5. Agree performance targets from expected launch traffic and run load tests on staging.
