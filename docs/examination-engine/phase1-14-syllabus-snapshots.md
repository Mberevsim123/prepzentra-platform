# Phase 1, solution 14: immutable syllabus classification snapshots

**Status: implemented, tested and approved.**

## Research and decision

The existing syllabus approval locks topic and subtopic rows, but the mappings point to mutable labels. PostgreSQL's [row-locking documentation](https://www.postgresql.org/docs/current/explicit-locking.html) describes how concurrent writers wait for those locks, and its [trigger documentation](https://www.postgresql.org/docs/current/trigger-definition.html) explains that triggers execute in the same transaction. Capture the IDs, codes and names of mapped topics and subtopics as they are at approval, in normalized append-only tables. Capture, approval and audit must commit or roll back together. Bounded staff-only reads expose the snapshot without N+1 queries.

Earlier approved syllabuses are not backfilled: today's names cannot reliably reconstruct past approvals. A missing snapshot must be explicit, never silently substituted with mutable live data. This increment snapshots classification labels and hierarchy only, not official syllabus text, examination or subject names, source rights, accreditation or independent academic verification. Parent statuses, sources and rights still require revalidation before any use. No protected content or real data is imported; no public endpoint is introduced.

## Acceptance criteria

Add non-destructive migration and snapshot header/topic/subtopic tables with restrictive relationships and database triggers rejecting updates and deletes. New approvals must atomically create one consistent snapshot, including topic-only cases, with the existing author/reviewer and authorization policies. Add bounded staff-only reads and explicit 404 for unknown or legacy snapshots. Preserve existing approved records unchanged. Test renames and archive after approval, direct update/delete protection, missing legacy snapshots, concurrent approval versus rename, audit failure rollback, permissions/MFA, migration, API contract and academic/marketplace regressions. All database operations stay in the repository. Document actual results, rollback and privilege limitations.

## API and operation

When an authorized reviewer approves a draft syllabus, the application captures topic and subtopic IDs, codes, names and their hierarchy while those rows are locked. It inserts a snapshot header and batched topic/subtopic rows before changing the syllabus status; the snapshot, review and audit are committed in one transaction. A topic-only syllabus produces an empty subtopic snapshot. Content is the staff-entered classification, not copied source text, and may be incomplete.

Staff with `catalogue.manage` can read `GET /api/v1/admin/academic/syllabus-versions/{id}/snapshot`, and bounded pages at `/snapshot/topics` and `/snapshot/subtopics` (the latter optionally filtered by `topic_id`). A missing snapshot returns 404, including for drafts, unknown versions and versions approved before this migration; callers must not fall back to live labels as if they were historic. Legacy approvals remain valid under their original workflow but lack these new snapshots; a future, explicitly reviewed correction or reapproval workflow is needed to establish a new historical record. No automatic backfill is attempted.

The shared catalogue permission, existing MFA policy with configurable super-admin exemption and CSRF apply. The permission is not academic-specific. These endpoints are staff-only; there is no public snapshot endpoint. Database triggers reject `UPDATE` and `DELETE` on snapshot rows and reject insertion once the locked syllabus is no longer a draft. The application has no mutation endpoint. This protects ordinary row operations, not database owners or superusers who can alter or disable triggers, use `TRUNCATE`, or change schema; production privilege separation and backups remain necessary. A sufficiently privileged direct database writer could also insert snapshot rows while a syllabus is a draft or change the syllabus itself, so the trigger is not a substitute for restricting database access.

Snapshots preserve classification labels and hierarchy at approval, not topic descriptions, official text, subject/examination labels, the status of all ancestors, accuracy, rights, or accreditation. Parent statuses and sources may change later. A reviewer is not automatically a qualified subject expert. Future consumers must revalidate applicable source, licence, current authority and exam/institution chain. Read pagination uses a header lookup, count and bounded page query; approval loads and locks all mapped classifications and performs batched writes, while the trigger checks the parent for each inserted row. Time, memory and contention grow with mapping size; no production load-test claim is made.

Migration `0032` adds three initially empty tables and their protection triggers; it does not modify or backfill existing syllabuses. Downgrade drops the tables, triggers and function and **all snapshots**, but preserves syllabus records and mappings; export snapshots first. No production database, seeding, source verification or deployment was involved.

## Verification

The final academic, permission, CSRF, API contract and marketplace regression suite passed **109 tests in 190.11 seconds** on a disposable database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

An initial focused run exposed a child-before-parent insert failure when a subtopic was present. The write order was corrected and inserts batched; the two previously failing tests then passed. The corrected snapshot, subtopic and existing syllabus suite passed **15 tests in 33.16 seconds** on a disposable database before additional batch and trigger assertions were added. Migration `0032` upgraded, passed `scripts/check_migrations.py`, downgraded to `0031` and upgraded again on a separate disposable database. A repeat rollback and upgrade preserved synthetic syllabus, topic mapping and subtopic records. Schema and OpenAPI documentation were regenerated. The test fixture drops the selected database's public schema: only use a disposable `TEST_DATABASE_URL`.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0032_syllabus_snapshots.py` and `backend/tests/integration/test_syllabus_snapshots.py`. Rights verification, source currency, historic legacy reconstruction, question content and public distribution remain future work.
