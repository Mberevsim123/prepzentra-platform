# PrepZendra — Backend

Secure educational resource marketplace, examination-preparation platform and recruitment information portal for
Nigeria. FastAPI three-tier modular monolith (PostgreSQL · Redis · private S3 storage), built sprint by sprint from the
*Backend Software Implementation and Agile Development Plan v2.2*.

**Status:** backend release candidate — 156 automated tests passing (87 % coverage), staging rehearsal 22/22
acceptance checks, backup restore verified. See [`docs/acceptance-report.md`](docs/acceptance-report.md).

## What's inside

| Area | Highlights |
|---|---|
| Identity | Argon2id, opaque hashed sessions (idle/absolute expiry, rotation, revocation), email verification, password reset, TOTP MFA + recovery codes, step-up auth, RBAC with 7 roles / 31 permissions, CSRF + origin checks, rate limiting, lockout |
| Catalogue & content | Categories (hierarchical), institutions, employers, products, versioned files, distribution-rights records with maker-checker, previews, recruitment posts with scheduling/expiry/revisions, pages, PostgreSQL full-text search |
| Commerce & payments | Server-side pricing, discounts with reservation, immutable order snapshots, mandatory idempotency, Paystack hosted checkout, HMAC-SHA512 webhooks, server-to-server verification, reconciliation, maker-checker refunds |
| Receipts & fulfilment | Sequence-numbered immutable receipts + PDF, entitlements, atomic download quotas, single-use grants, personalised watermarking |
| Platform | Transactional outbox + Celery workers, malware scanning (ClamAV) + PDF sanitisation in isolated processes, append-only audit trail, structured redacted logs, Sentry/OpenTelemetry hooks, NDPA data export/deletion requests, feature-flagged AI adapter |

## Quick start (local)

```bash
# Option A — Docker Compose (API, worker, scheduler, Postgres, Redis, MinIO, ClamAV)
docker compose up --build
docker compose run --rm -e PZ_NEW_PASSWORD='<choose-a-strong-password>' api \
    python -m app.cli create-user admin@example.com administrator

# Option B — bare metal
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.lock && pip install -e ".[dev]" --no-deps
cp .env.example .env                     # adjust DATABASE_URL / REDIS_URL
alembic upgrade head && python -m app.cli seed
uvicorn app.main:app --reload            # API → http://localhost:8000/docs
python -m app.workers.runner             # background worker + scheduler (second terminal)
```

Privileged users must enrol MFA (`POST /api/v1/auth/mfa/enroll` → `/auth/mfa/confirm`) before admin APIs unlock.

## Tests

```bash
cd backend
createdb prepzendra_test   # PostgreSQL + Redis must be running
pytest -o addopts="" -q --cov=app                       # full suite (unit, integration, security, concurrency, contract, performance)
pytest -o addopts="" -q tests/concurrency               # financial race-condition suite on real PostgreSQL
python scripts/check_migrations.py                      # model/migration drift gate
```

## Repository layout

```
backend/
  app/core/            config, database, security, dependencies, middleware, logging, rate limiting
  app/modules/         identity · catalogue · content · search · commerce · payments · receipts · fulfilment
                       notifications · administration · audit · operations · ai   (router/schemas/models/service/handlers)
  app/integrations/    payment (Paystack) · email · storage (S3/local) · scanning (ClamAV) · pdf · ai
  app/events/          transactional outbox
  app/workers/         Celery app, scheduled tasks, isolated processing, broker-less runner
  alembic/             migrations 0001–0003
  tests/               unit · integration · security · concurrency · contract · performance
  scripts/             export_openapi · generate_docs · check_migrations · mock_paystack · e2e_acceptance
infra/                 deploy, smoke test, backup/restore/verify, nginx
docs/                  architecture, ADRs, API (OpenAPI snapshot), database schema, security, financial integrity, runbooks
.github/workflows/     ci.yml (lint, tests, migrations, bandit, pip-audit, gitleaks, image scan, SBOM) · deploy.yml
```

## Key documents
[Architecture](docs/architecture.md) · [ADRs](docs/adr/README.md) · [API standards](docs/api/standards.md) ·
[Financial integrity](docs/financial-integrity.md) · [Database schema](docs/database/schema.md) ·
[Threat model](docs/security/threat-model.md) · [Permission matrix](docs/security/permission-matrix.md) ·
[Runbooks](docs/runbooks/README.md) · [Backlog & sprint record](docs/backlog.md) · [Acceptance report](docs/acceptance-report.md)

Frontend (Next.js) is out of scope until backend acceptance, per the plan. Simon retains final engineering
responsibility; AI-assisted code is reviewed and must pass CI like any other change.
