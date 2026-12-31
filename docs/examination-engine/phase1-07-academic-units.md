# Phase 1, solution 7: academic units and faculties

**Status: implemented, tested and approved.** The user approved this increment and requested a review of work through Phase 1-07; see the [review](phase1-through-07-review.md).

## Research and decision

Official sources distinguish [faculties, colleges, schools and institutes](https://unilag.edu.ng/academics/) and show that [faculty structures can change](https://unilag.edu.ng/when-the-future-calls-unilag-answers-with-new-faculties-and-a-new-vision/). The [NUC governance code](https://www.nuc.edu.ng/wp-content/uploads/2022/03/Final-and-Printed-copy-of-Code-of-Governance-for-Private-Varsities.pdf#page=24) also refers to faculties, schools and colleges. Specific source pages can differ over time, so do not seed a fixed list or infer current accreditation.

Model an academic unit scoped to an existing academic institution, with an institution-scoped immutable code, name, free-text unit label, source reference and lifecycle. A free-text label accommodates institution and country terminology without a hardcoded universal taxonomy. This increment is a flat classification: it does not represent college/faculty hierarchies, departments, programmes or admissions requirements. A source reference is an unverified staff assertion, not proof of accreditation.

## Acceptance criteria

Create a backward-compatible migration with restrictive parent foreign key, scoped uniqueness and data constraints. Provide paginated staff-only create, list, update and archive APIs; require an active institution to create, preserve immutable parent/code, reject unknown fields, apply existing catalogue permissions, MFA/exemption and CSRF, and audit mutations transactionally. Keep repository/service/router boundaries and constant-query list pagination. Verify duplicate scope, parent status, permissions, audit rollback, concurrency, migrations, API contracts and marketplace/academic regression. No public publication or content seeding is authorized.

## API and operation

`GET /api/v1/admin/academic/units` returns a bounded page and optionally filters by `institution_id`. `POST` accepts an existing active `institution_id`, a `code` of uppercase letters and digits with optional internal hyphens, `name`, `unit_type` and `source_reference`. The type and source are staff-entered text, not authoritative classifications or evidence of accreditation. Store confidential documents and credentials elsewhere. `PATCH /{id}` accepts `name`, `unit_type`, `source_reference` and `ACTIVE`/`ARCHIVED` status. Parent and code are immutable. The same code may be used at different institutions, but a duplicate within one institution returns 409. Invalid fields return 422 and missing records 404.

Routes require the existing shared `catalogue.manage` permission, with its MFA policy (including the configurable super-admin exemption) and browser CSRF rules. The permission is not academic-only. Writes and audit events share a transaction. Staff-only lists include archived entries. An institution may be archived after a unit is created without changing that unit's status; future public or programme consumers must revalidate the institution and country, verify the source and establish accreditation as appropriate. There is no public academic unit API.

Migration `0025` adds `academic_units` with a restrictive institution FK and an institution/code unique constraint. It seeds nothing. Downgrade drops the table and **all academic unit data**; export it first. Creation locks its parent institution to serialize against archiving, and a unique constraint arbitrates concurrent duplicates. The bounded list uses one count and one page query, with no per-result database lookup; exact counts and sorting can still grow with the data. No production load-test claim is made.

## Verification and files

On 2026-12-22, against isolated disposable PostgreSQL databases:

- The final academic, contract, permission, CSRF and marketplace regression suite passed **69 tests** after OpenAPI export: `pytest -o addopts='' -q tests/integration/test_academic_units.py tests/integration/test_academic_institutions.py tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin`.
- Earlier, the focused unit, institution and prior-contract checks passed **16 tests**. New tests cover scoped uniqueness, archived parents, concurrent duplicate creation and parent archive, authorization, MFA, service field restrictions, audit rollback and constant list-query counts with one and ten units.
- Migration `0025` was upgraded, downgraded to `0024` and upgraded again, preserving an existing synthetic academic institution, marketplace institution and user. `scripts/check_migrations.py` reported no model drift.
- Ruff, `git diff --check`, schema generation and OpenAPI export passed. No production database, deployment, accredited source verification or production load test was involved.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0025_academic_units.py`, integration tests `backend/tests/integration/test_academic_units.py`, and generated API/schema documentation. Tests must target a disposable `TEST_DATABASE_URL`: the test fixture resets its public schema.

The proposed next increment is academic programme classification, scoped and researched separately after review. Unit hierarchy, verified accreditation, institution-specific admission rules and subject combinations remain future work.
