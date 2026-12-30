# Phase 1, solution 2: examination classification

**Status: implemented, tested and approved.** An examination body can administer several distinct examinations; bodies and marketplace products are not themselves examination classifications. The existing institutions table is also a marketplace entity, so it remains unchanged here.

## Research and decision

[JAMB identifies UTME as its entrance examination](https://www.jamb.gov.ng/pdfs/2024/2024_EXAMINATION_MANUAL%28updated%29.pdf#page=7); [WAEC describes school and private WASSCE entries](https://waecnigeria.org/node/30), while [NECO lists several distinct examinations](https://neco.gov.ng/faq). These examples justify configurable examinations owned by a body, rather than hardcoded assumptions that a body has only one exam. They do not establish current dates, syllabus content, subject combinations or licensing rights.

Introduce an examination record linked to an existing body with an immutable code unique within that body, name and archive status. Admins manage it with existing `catalogue.manage` controls and audit. Public discovery requires the exam and its body to be active and the body to have at least one active association to an active country. No examination data is seeded. PostgreSQL's [foreign-key and unique constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) enforce identity and relationships.

Acceptance requires a non-destructive migration with safe downgrade; public bounded pagination and filtering by body; protected audited creation and update; strict validation, duplicate handling, archive and ancestor-archive behaviour; and integration, security, compatibility and migration tests. The catalogue is not an assertion of accreditation or eligibility. Syllabuses, subjects, admission criteria, historical content and frontend remain future tasks.

## API, security and operation

`GET /api/v1/academic/examinations` returns a page of visible examinations and optionally filters by UUID `body_id`. As in solution 1, page is 1–10000, page size is 1–100 (default 20), and the response includes `items`, `page`, `page_size` and `total`. Public reads are rate-limited under the existing rate-limiter policy. An active exam is hidden whenever its body is archived or has no active association to an active country.

`GET` and `POST /api/v1/admin/academic/examinations` list and create entries, and `PATCH /api/v1/admin/academic/examinations/{id}` updates their name or `ACTIVE`/`ARCHIVED` status. A creation payload is `{"body_id":"<body UUID>","code":"UTME","name":"Unified Tertiary Matriculation Examination"}`. The body must exist; code is uppercase letters, digits and internal hyphens and unique per body. Body and code cannot be changed via update. Unknown fields and invalid values return 422, a missing body or examination returns 404, and a duplicate code for a body returns 409. Staff lists include archived entries. The existing permission, staff MFA/exemption and CSRF policies apply; mutations are audited. See the [OpenAPI contract](../api/openapi.json) for complete schemas.

Migration `0020` creates `academic_examinations` with a restrictive body foreign key and scoped unique constraint; it leaves existing records intact and seeds no data. Its downgrade drops that table and **all** examinations stored in it: export data first. No production migration is performed by these instructions. A body and country association must first be configured before its examinations are publicly discoverable.

The composite unique index supports lookup by body and code, while discovery uses a bounded page plus an exact total and an existence check for active country associations. With a body filter, the leading index can narrow candidates; sorting and counting may still scan many matching rows as the catalogue grows. No load-test claim is made.

## Verification and files

On 2026-12-21 the following were run using an isolated PostgreSQL instance, with `TEST_DATABASE_URL` explicitly set to its disposable test database:

- `pytest -o addopts='' -q tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py tests/contract/test_openapi_contract.py`: **11 passed** after the final changes and OpenAPI export.
- `pytest -o addopts='' -q tests/security/test_permission_matrix.py tests/contract/test_openapi_contract.py tests/integration/test_catalogue_content.py`: **33 passed** against the previous contract before updating the OpenAPI snapshot.
- `ruff check app/modules/academic tests/integration/test_academic_examinations.py alembic/versions/20261221_0020_academic_examinations.py`: passed.
- Migration `0020` was applied, downgraded to `0019`, and applied again in a separate disposable database. An existing synthetic user and academic-country record survived; the examination table was absent after downgrade and present after the repeat upgrade. `scripts/check_migrations.py` reported models and migrations in sync.

Implementation is in `backend/app/modules/academic/{models,schemas,service,router}.py`, migration `backend/alembic/versions/20261221_0020_academic_examinations.py`, integration tests `backend/tests/integration/test_academic_examinations.py`, the security route matrix and `docs/api/openapi.json`. The prior task's general schema-document generator limitation remains open. No production database was modified, no academic records were seeded, and actual deployment has not been validated.

The proposed next solution is subject classification, scoped and researched separately after review. It must not assume admissions combinations, syllabus coverage, content rights or question accuracy.
