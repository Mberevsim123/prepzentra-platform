# Phase 1, solution 8: academic programme classification

**Status: implemented, tested and approved.**

## Research and scope

The [National Universities Commission](https://www.nuc.edu.ng/ccmas-unveiled-nuc-diamond-jubilee-celebrations/) describes a changing range of programmes and disciplines; [UNILAG's admissions office](https://www.admissions.unilag.edu.ng/programmes.html) lists programmes under institution-specific faculties. The NUC's [historical accreditation results](https://www.nuc.edu.ng/wp-content/uploads/2024/06/ACCREDITATTION-RESULTS-General.pdf) illustrate that accreditation is specific to an institution and programme and changes over time. These sources justify configurable programme classifications separate from offerings; they do not verify any entered record or its current accreditation.

Introduce a reusable global programme identity, with immutable unique code, name, staff-entered source reference, and active/archive lifecycle. It may represent Medicine and Surgery, Nursing, Computer Science or other programmes without a hardcoded list. It does not assert that an institution offers it, that two qualifications are equivalent, or that it is accredited. Institution/unit offerings, degrees, admissions, subject combinations, temporal accreditation, publication and seeding are separate future solutions. References are unverified text; keep credentials and confidential evidence elsewhere.

## Acceptance criteria

Provide staff-only bounded list, create, update and archive APIs with strict input validation, immutable codes, shared catalogue permission, existing MFA and CSRF policies, and transactional audit. Enforce uniqueness and data constraints in PostgreSQL; handle concurrent duplicates without N+1 queries. Keep persistence in the repository. Validate authorization, MFA, CSRF policy, lifecycle, duplicates and concurrency, audit rollback, contracts, migrations and existing academic/marketplace behavior. Document actual results and rollback limitations before requesting review.

## API, operation and limits

Staff with `catalogue.manage` can `GET` and `POST /api/v1/admin/academic/programmes` and `PATCH /api/v1/admin/academic/programmes/{id}`. Create using `code`, `name` and `source_reference`; codes contain uppercase letters and digits with optional internal hyphens. The code is immutable and unique across the classification catalogue. Update `name`, `source_reference` or `status` (`ACTIVE` or `ARCHIVED`). A duplicate code returns 409, an unknown ID 404, and malformed or unknown fields 422. Staff lists include archived records. No public endpoint is provided.

The existing shared catalogue permission, MFA policy including its configurable super-admin exemption, CSRF protection and audit conventions apply; the permission is not specific to academic programmes. Writes and audit events share a transaction. Exact counts and sorting may grow with the dataset; bounded pagination performs a count and a page query without per-result queries. There is no production load-test claim. Classifications can be renamed or archived; future references must consider historical snapshots and lifecycle state.

Migration `0026` adds one empty table, with database checks and a unique code. It does not modify existing marketplace or academic data. Downgrade drops the programme table and **all programme data**; export it first. No production migration, publication or seeding was performed.

## Verification

On 2026-12-22 the following suite passed **73 tests in 114.43 seconds**, against an isolated disposable PostgreSQL database. It covers programme validation, permissions and MFA, lifecycle, concurrent duplicates, audit rollback and constant list-query counts, alongside academic, OpenAPI, permission, CSRF and marketplace regression checks:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_academic_programmes.py tests/integration/test_academic_units.py \
  tests/integration/test_academic_institutions.py tests/integration/test_academic_syllabus.py \
  tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py \
  tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py \
  tests/integration/test_academic_catalogue.py tests/integration/test_admin_deletes.py \
  tests/integration/test_catalogue_content.py tests/contract/test_openapi_contract.py \
  tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

Migration `0026` upgraded, downgraded to `0025` and upgraded again on a separate disposable database. Synthetic existing user, marketplace institution and academic institution records remained; the table was present after re-upgrade. `scripts/check_migrations.py` reported no model drift. Ruff passed for academic code, the new tests and migration, and the documentation generator; generated schema and OpenAPI were refreshed.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0026_academic_programmes.py` and integration tests `backend/tests/integration/test_academic_programmes.py`. Tests must target a disposable `TEST_DATABASE_URL`: the test fixture resets its public schema. The next potential increment is institution-specific programme offerings, separately scoped and reviewed; admissions requirements and subject combinations remain future work.
