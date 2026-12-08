# ADR 0001: Backend modular-monolith boundaries

Status: proposed for Sprint 0 review. Based on the agreed architecture in the implementation plan; detailed choices and operational policies remain subject to their stated approvals.

## Decision

Use FastAPI and Python for one backend application with an API process and separately deployable background worker. PostgreSQL is the authoritative relational store; Redis is disposable cache and rate-limit infrastructure. Store PDFs and generated receipts in private S3-compatible storage. SQLAlchemy and Alembic manage persistence and migrations.

Organize business capabilities under `backend/app/modules`:

- `identity`: accounts, sessions, roles, permissions and recovery.
- `catalogue`: institutions, employers, categories, products, prices, file metadata and rights.
- `content`: jobs, pages, publication and search.
- `commerce`: carts, orders, payment attempts, refunds, reconciliation and receipts.
- `fulfilment`: entitlements, grants, watermarking and download audit.
- `notifications`: templates, preferences, delivery and retry.
- `operations`: audit, support, health and reporting.

Each module owns its data and exposes service interfaces to other modules. Do not write directly through another module's repository or use internal HTTP for ordinary module calls. Coordinate checkout and fulfilment transactionally; persist outbox events with the business change and process them after commit. External provider adapters belong in `integrations`; background execution belongs in `workers`. Keep the financial system of record in PostgreSQL.

## Repository

`backend/app` contains the application, `backend/alembic` migrations and `backend/tests` unit, integration and security tests. Root `infra`, `docs` and `.github/workflows` hold infrastructure, decisions/runbooks and CI respectively. Existing files are placeholders until their sprint implements them.

## Consequences

One codebase and database simplify transactional integrity and deployment initially, while module boundaries limit coupling. API and worker can scale independently. This decision does not authorize microservice extraction or make external provider calls transactional; provider outcomes require durable attempts and reconciliation. Revisit boundaries only when measured operational needs justify it.
