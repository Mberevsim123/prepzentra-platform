# Phase 1, solution 3: subject classification

**Status: implemented and tested; the user requested continuation.**

## Problem and research

Students need discoverable subjects scoped to their examination. [JAMB's 2026 manual](https://jamb.gov.ng/PDFs/2026/2026%20TRAINING%20MANUAL%20%20final.pdf#page=98) lists approved UTME subjects, [NECO](https://neco.gov.ng/exams/ssce-internal) describes subject groupings for SSCE Internal, and [WAEC](https://www.waecnigeria.org/faq?page=0) describes subject entry and changes over time. These sources establish that subject offerings are examination-specific and can change; they do not establish an eternal universal list or grant rights to import syllabus content.

## Decision and acceptance

Introduce independently managed subjects and a many-to-many examination/subject association. A subject can be reused across examinations where staff have verified it is appropriate; an association does not by itself assert syllabus equivalence or current eligibility. Codes are immutable and unique, with active/archive states for both subjects and associations. No data is seeded. Topics, syllabuses, programme requirements and year-specific subject rules are future work.

Public paginated discovery must show only active subjects with active associations to visible examinations, and support filtering by examination. Staff with the existing `catalogue.manage` permission can create, update, list and associate records; existing MFA/exemption, CSRF, audit and rate-limit policies apply. Add strict input validation, uniqueness and referential constraints, safe migration and rollback, and automated tests for access, validation, association, ancestor archiving, pagination and existing compatibility. Document commands, actual results, rollback risks and limitations before requesting review.

## API and operation

Paths have the `/api/v1` prefix. Public `GET /academic/subjects` optionally accepts `examination_id=<UUID>` and returns a page containing `items`, `page`, `page_size`, and `total`. Pages start at 1, with size 1–100 (default 20). Discovery requires an active subject and an active association to an active examination, an active body and at least one active body/country association to an active country. A subject linked to multiple eligible examinations appears once. The public route uses the existing academic rate-limit policy.

Staff with `catalogue.manage` can use `GET` or `POST /admin/academic/subjects` and `PATCH /admin/academic/subjects/{subject_id}`. Create with `{"code":"MATHEMATICS","name":"Mathematics"}`; codes are unique, immutable, and contain uppercase letters, digits or internal hyphens. Updates allow a name and/or `ACTIVE`/`ARCHIVED` status; creation starts active. The optional admin list filter `examination_id` includes archived associations. To manage an association, use `PUT /admin/academic/examinations/{examination_id}/subjects/{subject_id}` with `{"status":"ACTIVE"}` or `ARCHIVED`; repeating the request updates the same association. `GET /admin/academic/examinations/{examination_id}/subjects` lists associations, including archived ones.

Unknown fields and invalid input produce 422, missing records 404, and duplicate codes 409. Management uses existing permission, staff MFA/exemption and browser CSRF controls; changes are audited. Schemas are in the [OpenAPI contract](../api/openapi.json). Staff must verify data before entry. No subject data, syllabus content, or current exam eligibility is seeded or independently verified.

Migration `0021` adds `academic_subjects` and `academic_examination_subjects`, with unique subject codes, restrictive foreign keys and a composite association primary key. It leaves existing data unchanged. Downgrade drops both new tables **and all their data**; export subjects and associations before rollback. Migration testing uses a disposable database, not production.

Subject/examination lookups use composite indexes, while public listing applies an existence check and exact count. Results are sorted by name and ID; counting and sorting can still scan many records, so performance under production load is not claimed.

## Verification and files

On 2026-12-21, using an isolated PostgreSQL database explicitly selected through `TEST_DATABASE_URL`:

- `pytest -o addopts='' -q tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py tests/contract/test_openapi_contract.py`: **14 passed** after the final test changes and OpenAPI export. This covers association idempotency, reuse, pagination, validation, permissions, MFA, audit and archive propagation, including a separate ineligible body.
- `pytest -o addopts='' -q tests/security/test_permission_matrix.py tests/integration/test_catalogue_content.py`: **28 passed**. The academic and contract suite also passed against the previous contract before its update.
- `ruff check app/modules/academic tests/integration/test_academic_subjects.py alembic/versions/20261221_0021_academic_subjects.py`: passed. `git diff --check` passed.
- Migration `0021` was upgraded, downgraded to `0020` and upgraded again in a separate disposable database; an existing synthetic user and examination survived, and the two subject tables disappeared and returned as expected. `scripts/check_migrations.py` reported no pending model changes.

Changes are in `backend/app/modules/academic/{models,schemas,service,router}.py`, `backend/alembic/versions/20261221_0021_academic_subjects.py`, `backend/tests/integration/test_academic_subjects.py`, the security route matrix and `docs/api/openapi.json`. The schema-document generator limitation found during this task was subsequently repaired; see [solution 4](phase1-04-topics.md). No production migration, seed or deployment was performed.

The proposed next increment is subject topics and subtopics, scoped and researched separately after review. It must not imply syllabus alignment or import protected content.
