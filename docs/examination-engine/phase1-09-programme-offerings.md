# Phase 1, solution 9: institution-specific programme offerings

**Status: implemented, tested and approved.**

## Research and decision

[UNILAG's admissions office](https://admissions.unilag.edu.ng/programmes.html) lists specific programmes under faculties. The NUC's [historical accreditation results](https://www.nuc.edu.ng/wp-content/uploads/2024/06/ACCREDITATTION-RESULTS-General.pdf) record accreditation by institution, programme and year; an entry or historical result is not evidence of current accreditation. Model a staff-only institutional offering linked to one reusable programme, one academic institution and optionally one of its academic units. A staff-entered institution-scoped code permits distinct offerings of the same programme, without assuming equivalent degrees, modes or campuses. Store a source reference, not a claim that the source is verified.

Institution, programme, optional unit and code are immutable identity fields for this increment. A changed placement is represented by archiving the old record and creating a new one with a new code. Active parents are required for creation, but archiving or reactivating a parent later does not cascade to offerings. This is not a temporal accreditation, degree, admission, eligibility or publication workflow. Country status, source authenticity and rights require independent revalidation by any future consumer. No real data is seeded or published.

## Acceptance criteria

Provide staff-only paginated list with institution and programme filters, create, update and archive APIs. Database constraints enforce parent relationships, including the unit's institution, unique institution/code and valid fields. Serialize parent-state checks with concurrent archive operations. Apply strict schemas, service field allowlists, least-privilege existing permission, MFA/exemption and CSRF, and atomic audit. Test invalid and cross-institution references, duplicate and concurrent creation, parent archive races, permission/MFA, audit rollback, constant list-query counts, migrations, API contract and marketplace regressions. Persist only through the academic repository. Document actual commands, outcomes and rollback risks.

## API, controls and operation

`GET /api/v1/admin/academic/programme-offerings` provides a bounded staff-only page, optionally filtered by `institution_id` and `programme_id`. `POST` accepts those IDs, an optional `unit_id`, an institution-scoped `code`, `name` and `source_reference`. Codes contain uppercase letters and digits with optional internal hyphens. Institution, programme and any selected unit must be active at creation; a unit from another institution is rejected. `PATCH /{id}` accepts `name`, `source_reference` and `status` (`ACTIVE` or `ARCHIVED`). Identity fields cannot be changed. Staff lists include archived records. Missing references return 404, duplicate codes and archived parents return 409, and malformed or unknown fields return 422.

The shared `catalogue.manage` permission and its existing MFA policy, including the configurable super-admin exemption, apply along with CSRF protection and transactional audit. This shared permission is not academic-specific. The source reference is an unverified staff assertion: do not store credentials or confidential evidence in it. No public endpoint exists. Reactivation and later archival of parents do not revalidate or cascade offering state, and an active offering is not proof that its parents or country are active, the programme is currently offered or accredited, or admissions are open. Future consumers must check those conditions independently.

The repository locks the institution, programme and optional unit in that order during creation; their existing update paths lock the same rows. A composite foreign key prevents a unit/institution mismatch even when bypassing the API, and scoped uniqueness resolves duplicate races. List pagination performs one count and one bounded page query; exact counts and name sorting can still grow with data size. No production performance claim is made.

Migration `0027` adds the offering table and a composite unique constraint to existing units, without changing existing records. Downgrade drops the offering table and **all offering data** and removes the added unit constraint; export offerings before rollback. The unique constraint requires a table operation and index build, so assess locking and migration duration against a production-sized database before deployment. No production migration or seeding was performed.

## Verification

On 2026-12-22 the academic, API contract, permission, CSRF and marketplace regression suite passed **80 tests in 122.73 seconds**, against a disposable PostgreSQL database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_programme_offerings.py tests/integration/test_academic_programmes.py \
  tests/integration/test_academic_units.py tests/integration/test_academic_institutions.py \
  tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py \
  tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py \
  tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py \
  tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py \
  tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py \
  tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

After adding the assertion that the same code may be used at another institution, the focused command `TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q tests/integration/test_programme_offerings.py` passed **7 tests in 21.30 seconds** from `backend/`.

Migration `0027` was upgraded, checked for model drift, downgraded to `0026` and upgraded again on a separate disposable database. A repeat rollback and upgrade retained synthetic unit, academic institution, marketplace institution and user records. The migration check reported no drift. Ruff passed for the academic module, new test and migration and documentation generator; schema and OpenAPI documentation were regenerated.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0027_programme_offerings.py`, and `backend/tests/integration/test_programme_offerings.py`. The test fixture drops the public schema of its selected database: only use a disposable `TEST_DATABASE_URL`. Programme-specific admission requirements and subject combinations remain later tasks.
