# Phase 1, solution 17: combination dependency inspection

**Status: implemented, tested and approved.**

## Problem and research

An examination-combination link can remain approved after an associated subject, institution or programme is archived. The existing approval checks do not continuously validate parent states. [JAMB's IBASS eligibility tool](https://eligibility.jamb.gov.ng/) distinguishes entry mode, institution, programme and subject selections, and [JAMB emphasizes current institution-specific requirements](https://www.jamb.gov.ng/uploads/bulletins/acda093c-80ff-4de6-b5d9-0eb7377325dd.pdf#page=6). Those sources do not establish the accuracy or rights of local catalogue data. This task adds staff-only inspection of current stored dependency states, not a recommendation or eligibility decision.

Use one read-only SQL statement per link with joins and aggregate subqueries, keeping reads in the repository and avoiding per-subject queries. PostgreSQL's [read-committed isolation](https://www.postgresql.org/docs/current/transaction-iso.html) provides a consistent statement snapshot, which can become stale immediately after the statement; it is not a durable authorization or publication decision. No locks are held to guarantee later use.

## Acceptance criteria

Provide a bounded staff-only endpoint reporting the current statuses of the link, combination, admission requirement, offering, institution, institution country, optional unit, programme, examination, body and body-country association for the institution's country. Report subject totals, inactive or missing examination-subject associations and whether an approval snapshot exists. Return 404 for unknown links, respect permission and MFA, and preserve existing APIs. Do not infer eligibility, source accuracy, current admission cycle, accreditation, rights, or automatic remediation; no public endpoint, seed data or migration. Test current and archived dependencies, absent association and legacy snapshot, permissions/MFA, missing links, constant query count and existing regressions. Document limits and actual test results.

## Operation and limitations

`GET /api/v1/admin/academic/combination-examinations/{link_id}/dependencies` returns current status fields, the number of live combination members, a count of members whose subject or examination association is inactive or absent, and whether a combination snapshot header exists. An optional unit or body-country association is reported as null when absent. The body-country association is checked specifically against the institution's country; its presence does not prove the exam is offered there. An unknown link returns 404. The shared `catalogue.manage` permission and existing MFA policy, including its configurable super-admin exemption, apply; there is no public endpoint and the operation does not modify or audit catalogue records.

All data comes from a single SQL statement, with joins and a correlated member aggregate. It has constant application query count for one link rather than issuing a query for every subject. Work grows with the number of combination members (normally limited to 20 by the application), and indexed foreign-key and primary-key lookups support the joins. A database administrator could bypass those application limits. The result is a point-in-time observation, not a lock, reservation or promise that data will remain unchanged after the query. No production load test was performed.

These are staff-entered records and status checks only. No boolean claiming eligibility, current validity, accreditation, source authenticity, distribution rights, correct route, authoritative exam-country availability or suitability for publication is produced. The snapshot flag confirms a header exists; it does not verify snapshot completeness or provenance. Subject counts describe live membership, not the contents of a historical snapshot. No syllabus, expiry or cycle validation is included, and multiple approved versions remain unresolved. Future consumers must separately establish all relevant checks at their own transaction boundary. No production data, content, migration or deployment was changed; rollback removes the endpoint and requires regenerating OpenAPI documentation.

## Verification

The focused inspection suite passed **3 tests in 18.95 seconds** against a disposable PostgreSQL database. It exercises archived dependencies, missing and archived associations, subject status, absent legacy snapshots, anonymous/customer/editor/MFA denial, unknown links and constant application query counts with four and ten subjects. It also checks that no public route exists. A later rerun including an absent-unit case passed **3 tests in 13.60 seconds**. OpenAPI documentation was regenerated; no schema change or database migration is required. The test fixture drops the selected database's public schema, so never point `TEST_DATABASE_URL` at a development or production database.

The broader academic, marketplace, security, CSRF and API contract regression suite passed **120 tests in 233.32 seconds**:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

Ruff formatting and lint, documentation links and whitespace checks passed. A proposed next task is to review Phase 1 completeness against the original requirements and identify remaining verified-data and architecture gaps before choosing further implementation. Research, rights and academic-verification release gates remain open.
