# Phase 1, solution 20: current selection revalidation

**Status: implemented and tested; user requested continuation.** The user requested continuation after the audit; solution 19 remains recorded as implemented with continuation requested, not as an explicit verbal approval.

## Problem, research and decision

A selected admission requirement can outlive its supporting evidence or active parent records. [JAMB's eligibility checker](https://eligibility.jamb.gov.ng/) asks for the entry mode, institution, programme and results; a selected record alone cannot establish eligibility. Under PostgreSQL [Read Committed](https://www.postgresql.org/docs/current/transaction-iso.html), successive reads can observe different committed states. [Row locks](https://www.postgresql.org/docs/current/explicit-locking.html) serialize conflicting updates only while the transaction remains open.

Add one staff-only current-selection check, backed by a reusable repository guard that locks and rechecks the selected requirement, active parent chain and exact-scope current attested `REFERENCE` evidence. Share the existing selection parent/evidence checks to prevent policy drift. A positive result only reports those specific stored conditions at the time of checking; it does not certify academic accuracy, licence, publication permission, completeness, student eligibility or future validity. No public recommendation, data import, migration or phase transition is included.

## Acceptance criteria

Require the existing evidence-read permission and verified MFA, with 404 for a missing requirement and fail-closed conflict for unselected, unapproved, inactive-parent, missing, future, expired, withdrawn or wrong-scope evidence. Return only the requirement and evidence identifiers and the time checked. The repository guard must leave locks held in the caller's transaction, avoid per-record loops, refresh locked ORM state, and not commit independently. Its HTTP result cannot authorize a later action; future consumers must run their own guard and any dependent operation in the same transaction, add domain-specific checks, and recheck expiry before the operation. Test successful and negative paths, access control, concurrent withdrawal/parent updates, query bounds, regression and OpenAPI. Record actual results and remaining limits.

## Operation and constraints

`GET /api/v1/admin/academic/admission-requirements/{id}/selection-check` requires `academic.evidence.read` and a session with enrolled, verified MFA, including for super-admin sessions. Success returns `requirement_id`, `evidence_id` and a UTC `checked_at`; missing requirements return 404 and failed checks return 409. It does not change catalogue records or audit a read. There is no public endpoint and no licence or personal information is returned.

The repository guard obtains row locks in the existing order: requirement, offering, institution, programme, optional unit, country, then applicable evidence. It refreshes cached ORM instances and checks that the requirement is selected and approved, the parent chain is active, and matching requirement evidence is attested, current, for `REFERENCE` and the institution's exact stored country code. Evidence dates are checked again after locks are obtained. The selection operation now shares this parent/evidence check. Queries are bounded by a fixed number of records, not the size of a result list; evidence lookup still depends on database indexing and number of matching records. There has been no production load test.

The guard does not commit: the caller owns the transaction and its locks. The HTTP request ends its transaction before another request can rely on the returned result. Even inside one transaction, time can pass beyond the evidence expiry; a later action must recheck the time immediately before acting. For external side effects, locks do not protect the interval after commit: design a fresh authorization and delivery strategy. Additional checks are needed for combination and subject dependencies, syllabus, cycle appropriateness, legal rights and expert validation. An attested record is still a staff assertion. Source and rights statements are not independently verified and no real admission records are introduced.

No database migration is required. Rollback removes the endpoint and guard and restores the selection code, then regenerates OpenAPI; no catalogue data is removed. This solution does not close Phase 1 or authorize a move to Phase 2.

## Verification

The focused selection, evidence and revalidation suite initially passed **18 tests in 41.84 seconds**. A fourth revalidation test was then added for refreshing cached parents and checking expiry after the locks. The broader final-behavior regression passed **139 tests in 255.64 seconds**, including that test, the academic catalogue, marketplace catalogue, permission, CSRF and OpenAPI checks. Afterward, the endpoint's OpenAPI error descriptions were added and the contract and permission checks passed **16 tests in 48.89 seconds**. Tests use synthetic records and fake integrations, not live admissions data or third-party providers.

From `backend/`, the broader suite was run with an isolated disposable PostgreSQL database:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_requirement_revalidation.py tests/integration/test_requirement_selection.py \
  tests/integration/test_academic_evidence.py tests/integration/test_combination_dependency_inspection.py \
  tests/integration/test_examination_levels.py tests/integration/test_combination_snapshots.py \
  tests/integration/test_syllabus_snapshots.py tests/integration/test_syllabus_subtopics.py \
  tests/integration/test_combination_examinations.py tests/integration/test_subject_combinations.py \
  tests/integration/test_admission_requirements.py tests/integration/test_programme_offerings.py \
  tests/integration/test_academic_programmes.py tests/integration/test_academic_units.py \
  tests/integration/test_academic_institutions.py tests/integration/test_academic_syllabus.py \
  tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py \
  tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py \
  tests/integration/test_academic_catalogue.py tests/integration/test_admin_deletes.py \
  tests/integration/test_catalogue_content.py tests/contract/test_openapi_contract.py \
  tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

The fixture drops and recreates the test database's public schema; never point `TEST_DATABASE_URL` at a development, staging or production database. Ruff formatting and lint, OpenAPI export, documentation links and `git diff --check` were also checked. These tests do not establish production performance or academic correctness.
