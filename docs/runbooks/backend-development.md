# Backend development and identity operations

GitHub Actions is the primary environment for the full Sprint 1 checks. A local Docker installation is not required. The workflow runs PostgreSQL, Redis, security scans and container checks on a GitHub-hosted Linux runner; see [GitHub checks](github-checks.md). A configured workflow is not evidence that its checks passed.

## Local development without Docker

1. Use an available supported Python and `uv`. From `backend`, run `uv sync --locked --extra dev`. The checked-in Python version is the CI target; if an older Mac cannot install it or build a native dependency, use GitHub Actions for the full checks and use a compatible local interpreter where available.
2. Provide local PostgreSQL and Redis services. Copy `backend/.env.local.example` to `backend/.env` and configure the database credentials and Redis URL for those services. Generate a unique `MFA_ENCRYPTION_KEY` using the command in the template. Do not commit `.env`; use a secret manager outside local development.
3. From `backend`, run `uv run --locked --extra dev alembic upgrade head` and `uv run --locked --extra dev uvicorn app.main:app --host 127.0.0.1 --port 8000`. The API schema is at `http://127.0.0.1:8000/docs`. Configure a local SMTP server to receive verification and reset messages. The template's HTTP cookies and SMTP settings are for local use only.
4. To run the complete local test suite, point `DATABASE_URL` and `REDIS_URL` at isolated test services, set `MFA_ENCRYPTION_KEY` and `SECURE_COOKIES=false`, apply migrations, then run `uv run --locked --extra dev python -m pytest`. Never run migration or test commands against production.

## Identity setup

Register, retrieve the verification token from the configured mail service, verify it and log in. Send an `Origin` matching `ALLOWED_ORIGIN` on unsafe requests. After login, copy the `pz_csrf` cookie into the `X-CSRF-Token` header for authenticated unsafe requests. The session cookie is HttpOnly.

To bootstrap the first administrator, verify and log in as the intended user, enroll and confirm MFA. An authorized operator with database access then runs `uv run --locked python -m app.modules.identity.bootstrap EMAIL` from `backend`. This revokes existing sessions; log in again with a fresh OTP. Subsequent role changes require the `identity.manage_roles` permission and a session authenticated with MFA.

Health probes are `/health/live` and `/health/ready`. Redis failure closes access to API routes. Production needs a trusted-proxy configuration so rate limits identify real clients; do not trust arbitrary forwarded headers. Use HTTPS, secure cookies, TLS-protected SMTP and scoped credentials in staging and production. MFA codes are replay-protected. Email is currently synchronous and failed delivery requires a new verification or reset request. The durable outbox and retry workflows are Sprint 4 work.

## Migration precautions

Before applying migration `0004_identity_indexes` to an existing database, check for conflicting normalized emails:

```sql
SELECT lower(btrim(email)) AS normalized_email, count(*)
FROM users
GROUP BY lower(btrim(email))
HAVING count(*) > 1;
```

Resolve conflicts through an authorized account-reconciliation process before upgrading. The migration fails if conflicts exist; it does not merge accounts. Treat query results as personal data. Downgrading `0003_mfa_audit` removes MFA and audit tables; use only a reviewed rollback procedure and never perform the CI downgrade on production.

## Catalogue, content and file processing

Migration `0006_content_permissions` adds separate `catalogue.edit`, `catalogue.publish`, `content.edit` and `content.publish` permissions. It grants editors the editing permissions, publishers the publishing permissions, and administrators all four. Assign roles only to MFA-enrolled users through the identity API. A publisher must approve a submitted product, job or page. Published products also need current licensed rights and a clean, sanitized latest file; rights changes withdraw a published product for review.

For local file development, create a directory owned by the API and worker user with mode `0700`, then set `PREPZENTRA_QUARANTINE_DIR` to its absolute path. Start `uv run --locked python -m app.workers.main` separately from the API. The worker publishes approved scheduled jobs and processes pending PDFs. Upload raw `application/pdf` to `/api/v1/admin/files/uploads?product_id=...` with an authenticated editor session, origin and CSRF headers. The development limit is 10 MiB. Failed scans can be retried at `/api/v1/admin/files/{id}/retry`; infected files cannot be retried through that endpoint.

Scanning requires `PREPZENTRA_CLAMAV_SOCKET` pointing to a trusted ClamAV Unix socket and `PREPZENTRA_PDF_SANITIZER` pointing to an absolute executable path. The sanitizer must accept input and output file paths and reject unsafe or unsupported PDFs. It must run in a separately isolated, least-privilege environment with no network access; the subprocess resource limits alone are not isolation. The worker scans both the original and sanitized output and fails closed on errors. A real scanner, sanitizer and isolated execution environment are not supplied or verified by this repository. Local storage is a development adapter; a private S3-compatible adapter, secure retention and cleanup policy remain necessary before deployment. Compose shares a private development volume between API and worker but does not configure the scanner or sanitizer.

The API documents public search, catalogue, jobs, pages and administrative workflows at `/docs`. The search index migration is explicitly checked by PostgreSQL query-plan tests because Alembic cannot reliably compare PostgreSQL's normalized functional-index expressions. The Sprint 2 migration downgrade removes all catalogue, file, rights, job, page and revision records; back up and review a rollback plan before applying it to a database containing data.
