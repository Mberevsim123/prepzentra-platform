# Phase 1, solution 21: examination-combination revalidation

**Status: implemented, tested and approved.** The user requested continuation after solution 20.

## Problem and research

Approved examination links can outlive the selected requirement, examination, subject associations or supporting evidence. [JAMB's eligibility checker](https://eligibility.jamb.gov.ng/) asks for programme, entry mode and subjects and also considers other qualifications; an internally approved link is not a complete eligibility decision. PostgreSQL [row locks](https://www.postgresql.org/docs/current/explicit-locking.html) serialize updates while a transaction is open, but [Read Committed](https://www.postgresql.org/docs/current/transaction-iso.html) does not preserve a multi-query snapshot without appropriate locking.

Add a staff-only point-in-time examination-combination check and a repository guard for later same-transaction use. Reuse the approved link and combination validation plus the selected-requirement guard, and additionally require a complete matching approval snapshot, an active examination body and country association and current, attested `REFERENCE` evidence for the link and institution country. A passing check does not establish current-version selection among multiple approved links, eligibility, publication rights, accreditation, legal rights or academic correctness. No public recommendation, source import or migration is included.

## Acceptance criteria

Require evidence-read permission and verified MFA; fail closed for missing or inactive dependencies, invalid/missing snapshot, missing selected requirement or evidence, and missing/withdrawn/expired/wrong-scope link evidence. Use a bounded number of batched queries, lock the relevant records in an order compatible with the existing approval path, refresh ORM state and recheck evidence expiry. A successful response contains identifiers and check time only; its result must not authorize a later request. Preserve existing workflows. Test negative cases, authorization, snapshot mismatch, both evidence paths, concurrency, bounded queries and contract; document exact results and remaining limitations.

## Operation and limits

`GET /api/v1/admin/academic/combination-examinations/{id}/current-check` requires `academic.evidence.read` and a verified MFA session, including super-admin sessions. A passing result includes the link and selected requirement IDs, the matching requirement and link evidence IDs, and a UTC `checked_at`. Unknown links return 404; stale or missing prerequisites return 409. No public route, write, new data, audit event for a read, or migration is introduced.

The guard locks the approved link, approved combination, requirement, examination, combination members, examination-subject associations and subjects, then uses the existing selected-requirement guard to lock the active offering, institution, programme, optional unit, country and matching requirement evidence. It locks and checks the examination body and body-country association, checks the version-1 snapshot header and exact subject IDs and roles against live membership, then locks current link evidence. It checks both evidence validity intervals again at the final timestamp. Snapshots protect historical labels; this check compares IDs, roles and optional count rather than requiring unchanged current names. ORM entities used for decisions are refreshed. Queries are batched rather than issued per subject, with at most 20 members allowed by the existing application rules. There is no production load measurement.

The guard leaves transaction completion to its caller. A response is an observation, not a reservation for a future request; a later action must perform its own checks in the same transaction and recheck evidence expiry immediately before use. Locks do not cover external side effects after commit, and a privileged direct database writer can bypass application assumptions and snapshot protections. It does not establish source authenticity, licence, student eligibility, cycle applicability, examination level or the current version when multiple approved links exist. It does not check a syllabus, accreditation, all admission rules or academic expert approval. Rights attestations remain staff assertions. Actual admission data is not seeded and Phase 1 remains open.

Rollback removes the endpoint and guard, restores the previous approval helper if desired and regenerates OpenAPI; it does not remove data. Continue to use the existing test database isolation and deployment processes.

## Verification

An initial focused run found 29 SELECT statements against a planned ceiling of 25; repeated locked reads were removed. The subsequent focused run passed **14 tests in 45.87 seconds**. Two further assertions and a query-count comparison were added, then the full targeted academic, catalogue, API and security regression suite passed **144 tests in 312.33 seconds**. Tests include stale parent/association states, unselected requirements, missing legacy snapshot, mismatched membership, current and withdrawn evidence, final expiry recheck, role and MFA denials, concurrency, and identical application SELECT counts with four and ten subjects. These tests use synthetic data, not authentic admission requirements.

From `backend/`, the final run was:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_combination_revalidation.py tests/integration/test_requirement_revalidation.py \
  tests/integration/test_requirement_selection.py tests/integration/test_academic_evidence.py \
  tests/integration/test_combination_dependency_inspection.py tests/integration/test_examination_levels.py \
  tests/integration/test_combination_snapshots.py tests/integration/test_syllabus_snapshots.py \
  tests/integration/test_syllabus_subtopics.py tests/integration/test_combination_examinations.py \
  tests/integration/test_subject_combinations.py tests/integration/test_admission_requirements.py \
  tests/integration/test_programme_offerings.py tests/integration/test_academic_programmes.py \
  tests/integration/test_academic_units.py tests/integration/test_academic_institutions.py \
  tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py \
  tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py \
  tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py \
  tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py \
  tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py \
  tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

The fixture drops and recreates the configured database's public schema; never use a development, staging or production database. Ruff formatting and lint, OpenAPI export, documentation links and `git diff --check` were also checked. These results are not production load, security or academic certification.
