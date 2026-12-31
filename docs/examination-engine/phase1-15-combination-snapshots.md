# Phase 1, solution 15: immutable subject-combination snapshots

**Status: implemented and tested; awaiting review.**

## Research and decision

The approved combination model stores subject IDs and roles, while the subject names can be changed. [JAMB's IBASS guidance](https://www.jamb.gov.ng/Speeches-Presentation/CAPS_and_IBASS_manuals.pdf#page=34) distinguishes required subjects and optional choices; [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html) help serialize approval with concurrent subject changes. Capture subject IDs, codes, names, roles and optional count at approval in append-only snapshot tables. Approval, snapshot and audit must be atomic. Reads remain bounded and staff-only.

Existing approved combinations are not backfilled: present labels cannot establish what was approved historically. Missing snapshots must be explicit and never silently substituted with mutable current labels. The snapshot preserves the data staff approved, not its accuracy, rights, current validity, exam association or admission eligibility. Existing examination links still use live catalogue associations, and any future consumer must separately revalidate the full chain, source, rights and applicable rules. No real data or source content is imported and no public endpoint is introduced.

## Acceptance criteria

Add a backward-compatible migration with snapshot header and member tables, restrictive relationships and database guards against post-approval insertion, update and deletion. New approvals capture one internally consistent snapshot in the review transaction, with batched writes and existing author/reviewer security. Provide bounded staff-only reads and explicit 404 for legacy or unknown snapshots. Preserve existing approved combinations unchanged. Test required/optional and fixed-only cases, renames, legacy behavior, direct mutation guards, concurrent approval versus rename, audit rollback, permissions/MFA, constant query counts, migration, contracts and academic/marketplace regressions. All data access remains in the repository. Document actual results and limits.

## API and operation

An authorized reviewer approving a draft locks its subjects and captures their IDs, codes, names and required or optional roles, together with the optional-choice count. The snapshot header, batched member inserts, approval and audit record commit atomically. Fixed-only combinations have an optional count of zero. A concurrent rename is serialized with approval, so the snapshot records the labels seen by the approval transaction.

Staff with `catalogue.manage` can read `GET /api/v1/admin/academic/subject-combinations/{id}/snapshot` and bounded pages at `/snapshot/members`. Missing snapshots return 404 for drafts, unknown combinations and combinations approved before this migration; consumers must not present mutable current labels as historical data. Snapshots remain readable after archiving. No automatic backfill is attempted: a future reviewed correction or reapproval process would be needed to establish a new record for legacy combinations.

The existing shared catalogue permission, MFA policy with configurable super-admin exemption and CSRF protections apply. The permission is not specific to academic data. No public snapshot endpoint is provided. Database triggers reject snapshot updates and deletes and reject inserts after the parent leaves draft status. This guards ordinary row operations, not database owners or superusers who can alter or disable triggers, use `TRUNCATE`, or change the schema. A sufficiently privileged direct database writer could also insert snapshot rows while the combination is a draft or change the parent, so database privilege separation and backups remain necessary.

The snapshot preserves staff-entered combination details, not their accuracy, source rights, current validity, examination associations or admission eligibility. Examination links remain live associations. Future consumers must revalidate the full chain, current rules, source and licence. The model supports the existing required/optional structure, not arbitrary nested choice groups. Member pagination uses a header lookup, count and bounded page query. Approval locks and loads the subjects and batches member inserts; the trigger checks the parent for each member. Time, memory and contention grow with combination size; no production load-test claim is made.

Migration `0033` adds two initially empty tables and their protection triggers without backfilling existing combinations. Downgrade removes those tables, triggers, function and **all combination snapshots**, while preserving the combinations and their members; export snapshots before downgrade. No production database, source content or real data was changed.

## Verification

The focused snapshot and combination suites passed **19 tests in 53.43 seconds** on a disposable PostgreSQL database. They cover roles, fixed-only combinations, later renames and archiving, direct mutation guards, missing legacy snapshots, authorization and MFA, audit failure rollback, concurrent approval and rename, batch insertion and bounded listing. Migration `0033` upgraded, passed `scripts/check_migrations.py`, downgraded to `0032` and upgraded again on a separate disposable database; an existing synthetic combination and its member remained present. Schema and OpenAPI documentation were regenerated. The integration fixture drops the selected database's public schema, so only use a disposable `TEST_DATABASE_URL`.

The wider regression suite passed **114 tests in 222.64 seconds**, covering the academic catalogue, marketplace, permission matrix, CSRF and OpenAPI contract:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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
