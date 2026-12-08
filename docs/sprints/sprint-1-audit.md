# Sprint 1 completion audit

Status: implementation and local checks advanced; final acceptance remains pending external evidence.

| Plan item | Current evidence | Remaining work |
| --- | --- | --- |
| S1-01 Docker and CI | `uv.lock`, a GitHub Actions workflow for lint, typing, migration tests, integration tests, dependency/SAST/secret scans, container build, Compose smoke test and image scan. | Push and verify the workflow on GitHub; local Docker is unavailable. |
| S1-02 SQLAlchemy/Alembic | Identity, profile, MFA, audit and index migrations, exercised on isolated PostgreSQL. | Capture reviewed staging migration/rollback evidence. |
| S1-03 Account workflows | Register, verify, login/logout and reset APIs; local tests cover expiry, single-use tokens, SMTP delivery and a login/reset concurrency regression. | Verify configured provider and TLS delivery on staging. |
| S1-04 Security and authorization | Session rotation, CSRF/origin checks, MFA, RBAC and ownership-scoped profile APIs; local PostgreSQL/Redis tests include denial, role grants and session expiration. | Simon reviews implementation and actual GitHub security test results. |
| S1-05 Audit, limits and health | Identity audit events, request logs, Redis-backed limits and health endpoints with local tests. | Review audit coverage and trusted-proxy/rate-limit settings in staging. |
| Acceptance | Local tests, a locked production dependency audit, Bandit and a Gitleaks scan of a workspace snapshot excluding generated caches were run. | Obtain successful GitHub run, staging API and TLS provider evidence, review, demonstration and acceptance. |

The local SMTP test uses a synthetic server without TLS. The workspace snapshot scan does not replace a Git history scan. The GitHub workflow and container scan require a successful run on the pushed commit.
