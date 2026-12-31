# Phase 1, solution 11: structured subject combinations

**Status: implemented, tested and approved.**

## Research and decision

JAMB's [IBASS manual](https://www.jamb.gov.ng/Speeches-Presentation/CAPS_and_IBASS_manuals.pdf#page=34) describes required subjects and choosing a number from optional subjects. Its [eligibility checker](https://eligibility.jamb.gov.ng/) distinguishes entry mode, institution, programme and UTME selection. [UNILAG's requirements](https://admissions.unilag.edu.ng/assets/file/2025-2026_Admission_Requirements.pdf#page=3) illustrate more complex conditions that a single group cannot represent. Source availability does not establish rights, currency or accuracy.

Model one staff-only combination under an approved admission requirement version: all listed required subjects plus exactly `optional_count` subjects selected from one optional group. Staff can create multiple independently reviewed combinations for alternatives; no fixed programme, exam, subject or total count is hardcoded. Each subject can appear only once in a combination. This is not a complete language for overlapping choices, additional constraints, O-level grades, waivers or eligibility; do not use it to claim a complete admission rule. It is not a recommendation or publication workflow. Requirements and subject classifications are references, not immutable snapshots; future consumers must revalidate parent and source state, rights, academic accuracy and the intended examination. No real data is seeded or published.

## Acceptance criteria

Create a non-destructive migration with restrictive foreign keys, scoped code uniqueness and member uniqueness. Provide bounded staff-only list and create/approve/archive APIs with strict validation, independent reviewer, immutable API content, existing permissions, MFA/exemption and CSRF. Create and approve only against approved requirements and active subjects, serializing concurrent changes; audit atomically and keep all persistence in the repository. Validate duplicate or missing subjects, optional counts, cross-role duplicates, parent status, concurrency, authorization, audit rollback, constant list-query counts, migration and API/marketplace regressions. Document exact results and limitations before review.

## API, controls and limitations

`GET /api/v1/admin/academic/subject-combinations` lists bounded pages, optionally filtered by `requirement_id`. `POST` accepts `requirement_id`, an uppercase alphanumeric/hyphen `code`, `required_subject_ids`, `optional_subject_ids` and an integer `optional_count`. There must be 1–20 distinct subjects across both lists. When the optional group is empty the count must be zero; otherwise it must be between one and the size of that group. A combination with only optional or only required subjects is permitted. Codes are unique within the requirement version; semantically identical combinations with different codes are not detected.

Creation requires an approved requirement and active subjects. A different authorized staff member may `POST /{id}/approve`; approval rechecks the parent, members and active subjects. Approved combinations may be archived with `POST /{id}/archive`. Lists include all statuses; content is immutable through the API, including drafts. Corrections require a new code. Missing parent/subject returns 404, duplicate code or invalid state returns 409, self-review returns 403, and invalid fields or member lists return 422.

These routes use shared `catalogue.manage`, the existing MFA policy including the configurable super-admin exemption, CSRF protection and transactional audit. The permission is not academic-specific. The requirement's source and rights references are staff assertions, not verified evidence, and are not retrieved. Approval is an internal attestation, not proof of expertise, rights or admission eligibility. No public endpoint exists. This design does not validate that subjects are registered for a particular exam, enforce UTME-specific total counts or English requirements, identify the current requirement version, or support multiple optional groups and overlapping constraints. It must not be used as a complete eligibility or recommendation rule without further research and validation. Archiving the requirement or a subject after approval does not cascade; future consumers must revalidate them, the full institution/offer chain, current sources and rights. Subject names and statuses can change because member IDs are not snapshots. Direct database modification can bypass API immutability and cross-row count checks.

Creation locks the requirement and then active subjects in ID order; approval locks the combination, requirement and subjects, serializing with their existing archive operations. The member table has a composite primary key to prevent duplicates across roles. API validation checks group sizes at creation, and approval rechecks membership and optional count; these cross-row rules are not database constraints. Staff lists execute a count, a bounded page query and one batched member query when results exist; they do not perform a query per combination. Exact count, sorting and offset costs grow with the dataset; no production load-test claim is made.

Migration `0029` adds two initially empty tables. Downgrade drops both tables and **all combination data**; export it first. No production migration, seeded combinations, publication, source verification or content import was performed.

## Verification

The academic, permission, CSRF, API contract and marketplace regression suite passed **90 tests in 145.19 seconds** against an isolated disposable database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

On 2026-12-22, the focused subject-combination suite passed **6 tests in 17.20 seconds** on a disposable PostgreSQL database. It covers required/optional validation, strict count types, duplicate and missing subjects, authorization and MFA, independent review, concurrent duplicates, parent archive races, audit rollback, database member uniqueness and list-query counts at one and ten results. The migration upgraded, passed `scripts/check_migrations.py`, downgraded to `0028` and upgraded again on a separate disposable database. A second rollback and upgrade preserved synthetic admission requirement, subject and offering records. Ruff passed for the academic module, new migration and tests and documentation generator; schema and OpenAPI docs were regenerated. Never run the tests against a non-disposable database: their fixture drops the selected database's public schema.

After two approval-versus-parent-archive cases were added, the focused command `TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q tests/integration/test_subject_combinations.py` passed **8 tests in 23.61 seconds** from `backend/`.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, `backend/alembic/versions/20261222_0029_subject_combinations.py` and `backend/tests/integration/test_subject_combinations.py`. A future solution must address more expressive rules, rights and current verified data before any public recommendation or eligibility decision.
