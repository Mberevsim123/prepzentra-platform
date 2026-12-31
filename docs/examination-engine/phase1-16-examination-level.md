# Phase 1, solution 16: examination-level classification

**Status: implemented, tested and approved.**

## Research and decision

The original plan requires practice questions appropriate to the examination level. The catalogue currently identifies examinations but has no level classification. [JAMB describes UTME as a tertiary entrance examination](https://www.jamb.gov.ng/pdfs/2024/2024_EXAMINATION_MANUAL%28updated%29.pdf#page=7), while [WAEC describes separate school and private WASSCE entries](https://waecnigeria.org/node/30); neither source establishes a universal taxonomy or classifies the platform's records. Store an optional, configurable level code on each examination for staff management. Do not infer or seed classifications for existing records. PostgreSQL documents [adding nullable columns](https://www.postgresql.org/docs/current/ddl-alter.html); the migration retains existing records with an unknown level.

This field is an unverified staff assertion, not a syllabus, a proof of difficulty, an admission decision or authorization to publish questions. It is not a complete taxonomy or a substitute for academic review. Do not use it for student recommendations, question selection or publication until a separate reviewed validation workflow is implemented. Keep the field out of the public API at this stage.

## Acceptance criteria

Add a nullable, bounded, uppercase code with database and service validation; permit authorized staff to create, update and explicitly clear it while preserving existing clients and rejecting invalid values. Do not accept it on unrelated catalogue types. Preserve existing authorization, MFA, CSRF, audit and repository-only persistence. Add an initially null, non-backfilled migration with documented downgrade. Test legacy requests, assignment and clearing, service and database validation, audit, permissions, API contract, migration and academic regressions. Record exact results and limits.

## Operation and limitations

Authorized staff can optionally provide `level_code` when creating an examination using `POST /api/v1/admin/academic/examinations`, or assign and clear it using `PATCH /api/v1/admin/academic/examinations/{id}`. The admin response and listing include the nullable field. The value is a code of at most 40 uppercase letters or digits separated by single hyphens; API input whitespace is stripped. Other examination fields still reject explicit null on update. Existing create payloads remain valid, and public examination responses do not include this staff-only field. No public query or selection algorithm uses it.

The existing `catalogue.manage` permission, MFA policy including its configurable super-admin exemption, CSRF and transaction-scoped audit apply. The level is checked at the API, service and database boundaries. Audit records identify the actor and changed field; they do not preserve old and new level values. The code is mutable and not versioned or independently reviewed, and different staff can use inconsistent codes. It cannot be treated as verified classification or a historical snapshot. This increment introduces no controlled vocabulary, academic claims, question selection or content rights decision. No official level data was imported or verified.

The existing repository update locks one examination row and writes one audit event; no per-item data lookup or N+1 query is introduced. Existing list pagination is unchanged and there is no level index or filter. Code validation is linear in the bounded code length. Large catalogues, real-world workload and production lock duration have not been load tested.

Migration `0034` adds a nullable column and a check constraint, with no default or backfill. PostgreSQL must acquire table locks and may scan existing rows to validate a new constraint; plan production rollout accordingly. Downgrade removes the constraint and column, **discarding all configured level codes**, but preserves examinations; export the codes first. No production database or deployment was changed.

## Verification

The focused level, examination and repository suite passed **9 tests in 20.27 seconds** on a disposable PostgreSQL database. It covers legacy requests, create/update/clear, public response isolation, malformed input at the API, service and database, unauthorized users and MFA, auditing and rollback on audit failure. Migration `0034` upgraded, passed `scripts/check_migrations.py`, downgraded to `0033` and upgraded again on a separate disposable database; the two existing synthetic examinations remained present and had null level codes. The integration fixture drops the selected database's public schema, so never point `TEST_DATABASE_URL` at a development or production database. Schema and OpenAPI documentation were regenerated.

The broader academic, marketplace, permission, CSRF and API contract regression suite passed **117 tests in 288.43 seconds**:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

Ruff formatting and lint passed for the academic module, new test and migration; local documentation links and whitespace checks also passed. The next solution should be scoped after review, with existing research, rights and academic-verification gates still open.
