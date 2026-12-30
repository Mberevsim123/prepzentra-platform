# Phase 1, solution 10: admission requirement versions

**Status: implemented, tested and approved.**

## Research and scope

[JAMB's eligibility checker](https://eligibility.jamb.gov.ng/) distinguishes entry mode, institution, programme, qualifications and UTME subject combinations. Its [IBASS manual](https://www.jamb.gov.ng/Speeches-Presentation/CAPS_and_IBASS_manuals.pdf#page=32) shows institution-specific programme requirements, while [UNILAG's published requirements](https://admissions.unilag.edu.ng/assets/file/2025-2026_Admission_Requirements.pdf) demonstrate that admission conditions can be complex and cycle-specific. Source availability does not establish redistribution rights or current accuracy.

Create an immutable, staff-only requirement version scoped to a specific programme offering, admission cycle and configurable entry route. Staff enter an original requirement summary and references for the authoritative source and rights evidence; they must not copy protected material without permission or include confidential evidence in these fields. A different authorized staff member may approve the record, and approved versions may be archived. Approval is an internal attestation, not independent proof of accuracy, rights, accreditation or eligibility. Corrections require a new version. This increment provides no public endpoint, seed data, structured subject combinations, automated admission decisions or student recommendations; these require separate design and review. Parent or source status can change later, so future consumers must revalidate it.

## Acceptance criteria

Create a non-destructive migration with scoped uniqueness, foreign keys and data/review constraints. Implement bounded staff-only list, creation, approval and archive APIs with immutable records, existing permission, MFA/exemption, CSRF, transactional audit and repository-only persistence. Require an active offering at creation and approval; lock rows to serialize transitions with parent archiving. Require independent approval and enforce lifecycle and status constraints. Test invalid references, input and duplicate versions, staff/customer/MFA permissions, concurrent operations, audit rollback, query counts, contract, migrations and academic/marketplace regressions. Record exact results and limitations.

## API, controls and operation

Staff with `catalogue.manage` may list through `GET /api/v1/admin/academic/admission-requirements`, optionally filtering by `offering_id`. `POST` accepts `offering_id`, `cycle`, `entry_route`, `version`, `summary`, `source_reference` and `rights_reference`. Text is trimmed and length-bounded. The offering must exist and be active. A record begins in `DRAFT`; all content is immutable through the API, including drafts. A different authorized staff member may `POST /{id}/approve` when the offering is active; an approved record can be archived with `POST /{id}/archive`. A record cannot be restored or edited; create a new version for corrections. Missing records return 404, duplicates or invalid transitions 409, self-review 403 and invalid input 422.

Uniqueness covers offering, cycle, entry route and version. The strings are staff-defined and case-sensitive: the system does not normalize them or choose a current version. Multiple approved versions can exist for the same cycle and route. A future recommendation or publication workflow must explicitly resolve version selection, verified effective dates, source currency, parent status, rights, academic accuracy and expert authority before use. Only the offering's own active state is checked; it does not establish that its institution, unit, programme or country is active or that a programme is accredited. No output from this feature is an admission or eligibility decision.

The existing shared `catalogue.manage` permission, MFA policy (including configurable super-admin exemption), CSRF protection and transactional audit apply. The permission is not academic-specific. Source and rights references are staff assertions; neither is retrieved or verified. Do not store personal information, credentials or confidential evidence in these fields or summaries. The API does not provide a public endpoint or allow editing; direct database administrators are outside its immutability guarantee. Creation and approval lock the offering row, while transitions lock the version row, serializing them against offering archival and competing transitions. Bounded lists use a count and a page query; exact counts and sorts can grow with data and no production load-test claim is made.

Migration `0028` adds an initially empty table, restrictive foreign keys and review and uniqueness constraints. Downgrade drops the table and **all requirement data**; export it first. No production migration, source verification, content import or data seeding was performed.

## Verification

On 2026-12-22 the final targeted suite passed **84 tests in 136.33 seconds**, covering admission, academic, contract, permission, CSRF and marketplace regressions on a disposable database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_admission_requirements.py tests/integration/test_programme_offerings.py \
  tests/integration/test_academic_programmes.py tests/integration/test_academic_units.py \
  tests/integration/test_academic_institutions.py tests/integration/test_academic_syllabus.py \
  tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py \
  tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py \
  tests/integration/test_academic_catalogue.py tests/integration/test_admin_deletes.py \
  tests/integration/test_catalogue_content.py tests/contract/test_openapi_contract.py \
  tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

The initial suite run had one failed assertion: an absent PATCH route returned 404 instead of the test's expected 405. The test was corrected, an audit-failure approval rollback check added, and the focused admission suite passed **4 tests in 11.57 seconds** before the successful full rerun. Query counts were compared with one and ten requirement versions. Concurrency tests cover duplicate creation and approval racing with offering archive; these tests do not establish production-load performance.

Migration `0028` was upgraded, checked for model drift, downgraded to `0027` and upgraded again on an isolated disposable database. Synthetic unit, academic institution, marketplace institution and user records survived. A second rollback and upgrade also preserved synthetic programme, offering and unit records. Ruff passed for academic implementation, the new migration and tests, and the documentation generator; schema and OpenAPI docs were regenerated. The test fixture resets its selected database's public schema, so use only a disposable `TEST_DATABASE_URL`.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0028_admission_requirements.py` and `backend/tests/integration/test_admission_requirements.py`. Structured subject combinations and eligibility evaluation remain separate future work.
