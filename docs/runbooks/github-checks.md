# GitHub checks for the backend

The repository workflow is `.github/workflows/backend.yml`. After this project is placed in a GitHub repository and pushed, open the Actions tab and inspect the **Backend checks** run for the exact commit. The first hosted workflow run is required to establish the CI evidence for this project.

The workflow uses a GitHub-hosted Linux runner, so the laptop does not need Docker. It has three jobs:

- **test** installs the `uv.lock` dependencies, runs lint and type checks, migration upgrade/downgrade and drift checks, PostgreSQL/Redis integration tests, a local synthetic SMTP test, a production dependency audit and Bandit static analysis.
- **secrets** checks repository history with Gitleaks. Keep actual credentials out of Git history and rotate any credential found there.
- **container** builds the locked image, starts the Compose stack, applies migrations, checks readiness and OpenAPI, and scans the image for high and critical vulnerabilities with Trivy. The job tears down its disposable stack afterward.

The `test` job's database password and MFA key are fixed synthetic values for an isolated CI service only. Never use them in staging or production. The container scan, image build, actual GitHub runner behavior and secret-history scan remain unverified until a run completes. Review each failure rather than disabling a gate to make it green.

Before treating Sprint 1 as accepted, capture the successful run link and commit, review the code and security findings with Simon, verify the staging API and configured TLS mail provider, demonstrate the increment and record acceptance. Staging configuration and deployment are separate from CI and require the appropriate infrastructure and credentials; this workflow does not deploy or publish anything. Configure branch protection and required checks in GitHub when the repository is available.
