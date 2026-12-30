# Examination engine: original-prompt audit through solution 19

**Review date:** 2026-12-22. This is an evidence-based review of the local working tree against the user's original examination and subscription engine request. It does not approve solution 19, establish production deployment or verify live records and permissions. The prompt is the user-supplied “PREPZENTRA — INTELLIGENT EXAMINATION AND SUBSCRIPTION ENGINE”; the [backlog](backlog.md) remains the tracker.

## Assessment

The architectural direction is consistent with the original phased modular-monolith plan: the new academic catalogue uses the existing FastAPI/PostgreSQL/Alembic stack, keeps repository operations separate from service and router layers, and provides schema and API contracts. It is a foundation, not a complete examination service. Phase 0 has unresolved research and decision gates, Phase 1 is still incomplete, and Phases 2–7 have not been implemented as this project. User authorization to continue incremental work did not waive the outstanding gates or authorize publication.

| Original requirement | Current evidence | Status and what remains |
| --- | --- | --- |
| Phase 0 assessment, research, threat model and architecture | [Assessment](assessment.md), [research coverage](research-coverage.md), [rights register](rights-register.md), [threat model](threat-model.md), [ADR 0001](adr-0001-boundaries.md). | Assessment and design records exist. Research, permissions, legal/privacy decisions and detailed design/security acceptance remain incomplete. The user approved the general separate-entitlements and typed-sale direction; historical wording in the architecture/threat-model records predates that approval. |
| Phase 1 countries, bodies, examinations, subjects, topics, subtopics, programmes and institutions | [Academic models](../../backend/app/modules/academic/models.py), [repository](../../backend/app/modules/academic/repository.py), [router](../../backend/app/modules/academic/router.py), migrations `0019`–`0036`, solution records and OpenAPI. | Staff management and public classification discovery are implemented; verified launch content and student programme selection are not established. Existing academic units are flat and may not express every institutional hierarchy. Country code format is not proof of an assigned ISO code. |
| Syllabus versions, admission requirements and combinations | Solutions [5](phase1-05-syllabus-mapping.md), [10–12](phase1-12-combination-examinations.md), [13–17](phase1-17-combination-inspection.md), [18](phase1-18-academic-evidence.md) and [19](phase1-19-requirement-selection.md). | Versioning, review, snapshots, dependency inspection, evidence records and staff selection exist. Some earlier approvals may lack snapshots; combination rules do not express all grades, waivers or nested alternatives. Evidence and selection are assertions and can become stale. Public JAMB recommendations, WAEC/NECO registered subjects and career recommendations are not implemented. Solution 19 awaits user review. |
| Nigerian admission cycles and authoritative material | [Institution sources](nigeria-institution-sources.md) and [research coverage](research-coverage.md). | No exhaustive verified institution/programme/route dataset exists for either 2026/27 or 2027/28. No authenticated, rights-cleared five-to-ten-year historical objective-question inventory or complete verified syllabus set is established. Public availability is not a licence; no qualified academic reviewer or rights evidence has been supplied. |
| Phase 2 subscriptions and separate PDF entitlements | [Architecture validation](architecture-validation.md) and existing commerce/payment/fulfilment modules. | Existing marketplace infrastructure is a reuse candidate, not a subscription implementation. Typed sales, subscription plans, verified activation, renewal, expiry, history, refunds/revocation and subscription notifications require separate design and tests. Mixed carts, manual settlement and financial edge cases remain decisions. |
| Phases 3–4 question bank, agents, practice and analytics | Existing generic [agents](../../backend/app/modules/agents) and academic catalogue. | No examination-specific question bank, question-generation/review pipeline, exam agents, learning-mode practice/answer evaluation, adaptive selection or student mastery system is established by these increments. Existing generic agents must not be mistaken for the requested exam agents. |
| Phases 5–7 reliability, security acceptance, UI and release | Existing platform infrastructure and earlier targeted regressions. | Exam-specific durable queue and worker controls, spending limits, backend acceptance, shared practice UI and navigation, accessibility, load testing, end-to-end validation and deployment readiness remain future work. Timed mocks and recurring billing are subsequent features. |

## Control and release gaps

- Most academic management still uses the shared `catalogue.manage` permission and inherits the existing configurable super-admin MFA exemption. Evidence and selection endpoints use dedicated evidence permissions and explicitly require verified MFA. The public academic limiter's Redis-unavailable behavior is fail-open. These are scoped observations, not a complete security assessment.
- A selected requirement only reflects checks at selection time. Evidence expiry or withdrawal and archived dependencies do not automatically clear it. No consumer may infer current validity, publication rights or student eligibility from `is_selected` alone; later decisions need their own complete current validation.
- The existing marketplace has payment verification, receipt and financial controls, but prior tests do not prove that a future subscription flow maintains those guarantees. Detailed sale type, allocation, mixed cart, idempotency, refund/chargeback, renewal and revocation policies still need design and scenario tests.
- Existing migration checks used isolated synthetic data, not a production-size dataset or rolling deployment. Several downgrades remove newly created academic data. Live configuration, existing records, backup/restore and deployment compatibility were not inspected.
- Academic implementation, migrations and examination-engine documents are uncommitted in the local working tree at review time. No assertion is made about their presence on the remote or in production.

## Evidence and limitations of this review

Inspected the original prompt, current backlog, solution and research records, academic model/router/service/repository symbols, working-tree status, and searched `backend/app` and `frontend/src` for subscription, question-bank and practice-session concepts. A text search is not a formal proof of absence. The documented prior selection increment reports 135 targeted regression tests and, after its final audit change, five focused tests; those historical results are not a full-product test or a new execution by this review. Existing marketplace financial baseline tests and migration checks are recorded in the referenced documents; they do not exercise future subscriptions or real providers. No live database, third-party permissions, deployed service, production load test or penetration test was examined.

For this review, Ruff passed on the academic module and selection tests, and the focused evidence and requirement-selection integration suites passed **15 tests in 42.33 seconds** against an isolated disposable PostgreSQL test database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_requirement_selection.py tests/integration/test_academic_evidence.py
```

The test fixture drops and recreates the configured database's public schema; never use a development, staging or production database. The documentation link/whitespace checker and `git diff --check` were also run for this review; neither verifies external source accuracy.

## Ordered continuation

1. Review solution 19; this audit is not an approval. Continue only one solution at a time after approval.
2. Finish Phase 1 by decomposing its remaining gaps into separately reviewed increments: current evidence/dependency validation at actual point of use; adequate admission-rule representation; verified, cycle-specific source and data coverage and reviewer/rights processes; relevant classification, permission, migration and API tests. Do not treat this list as approval to implement all items at once or invent requirements/data where authoritative evidence is unavailable.
3. Before Phase 2, reassess the remaining Phase 0 and Phase 1 release gates and the user's instruction to close Phase 1 gaps. Resolve external rights, expert and policy dependencies with the relevant owners rather than fabricating evidence.
4. Only then decompose Phase 2's subscription and financial integration into individually researched, implemented, tested and approved solutions. Follow Phases 3–7 in their specified order.
