# Sprint 1: Foundation and identity

Status: GitHub checks passed. The owner authorized Sprint 2 on 8 December 2026 and deferred staging verification during development. Independent review and staging evidence remain outstanding.

The backend includes registration, email verification, login/logout, password reset, profile fields, hashed sessions and tokens, CSRF and origin checks, privileged MFA and role permissions, audit records, Redis rate limiting, health probes, migrations and an administrator bootstrap. Database access is centralized and identity queries are kept in the repository.

## Verification evidence

- 18 PostgreSQL/Redis, security and SMTP adapter tests passed against isolated local services; a regression test covers serialization of concurrent login and password reset. The fresh migration upgrade, rollback, drift check, lint and typing checks also passed.
- `uv.lock` resolves the dependency set; the locked production dependency export was checked for known vulnerabilities. Bandit static analysis and a Gitleaks scan of a workspace snapshot excluding generated caches were run.
- [GitHub Backend checks](https://github.com/Mberevsim123/prepzentra-platform/actions/runs/48043302772) passed for commit `9709e83`, including 18 tests, migration checks, lint, typing, dependency and secret scans, SAST, a container build, Compose smoke test and image scan.

## Acceptance still pending

- Check that the latest commit has a successful **Backend checks** run before acceptance.
- Configure and verify a staging deployment, OpenAPI and an approved TLS mail provider. The local SMTP test uses a synthetic server without TLS and does not establish provider delivery.
- Simon reviews the code, security results and eventual staging evidence, demonstrates the increment, and records acceptance. The owner authorized Sprint 2 while deferring staging.

A GitHub-hosted runner is the chosen alternative to local Docker. The synchronous SMTP adapter does not retry failed messages; users must request another verification or reset message. Durable outbox, email retries and full notification workflows remain Sprint 4 scope. The optional phone number, region and state of origin are editable profile fields; business-specific validation and meaning have not been established.
