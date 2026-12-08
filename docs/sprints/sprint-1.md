# Sprint 1: Foundation and identity

Status: implementation and local verification progressed; sprint acceptance remains pending GitHub and staging evidence.

The backend includes registration, email verification, login/logout, password reset, profile fields, hashed sessions and tokens, CSRF and origin checks, privileged MFA and role permissions, audit records, Redis rate limiting, health probes, migrations and an administrator bootstrap. Database access is centralized and identity queries are kept in the repository.

## Evidence prepared locally

- 18 PostgreSQL/Redis, security and SMTP adapter tests passed against isolated local services; a regression test covers serialization of concurrent login and password reset. The fresh migration upgrade, rollback, drift check, lint and typing checks also passed.
- `uv.lock` resolves the dependency set; the locked production dependency export was checked for known vulnerabilities. Bandit static analysis and a Gitleaks scan of a workspace snapshot excluding generated caches were run.
- GitHub Actions is configured to run locked installs, lint, typing, migration checks, tests, dependency and secret scans, SAST, a container build, Compose smoke test and container scan on hosted Linux; its syntax passed actionlint locally. See [GitHub checks](../runbooks/github-checks.md).

## Acceptance still pending

- Push the project to a GitHub repository and inspect a successful **Backend checks** run for the exact commit. The GitHub workflow, secret-history scan, container build and image scan must be verified on the pushed commit.
- Configure and verify a staging deployment, OpenAPI and an approved TLS mail provider. The local SMTP test uses a synthetic server without TLS and does not establish provider delivery.
- Simon reviews the code, security results and staging evidence, demonstrates the increment, and records acceptance. Obtain the owner's approval before Sprint 2.

A GitHub-hosted runner is the chosen alternative to local Docker. The synchronous SMTP adapter does not retry failed messages; users must request another verification or reset message. Durable outbox, email retries and full notification workflows remain Sprint 4 scope. The optional phone number, region and state of origin are editable profile fields; business-specific validation and meaning have not been established.
