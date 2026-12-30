# Phase 1, solution 4: topics and subtopics

**Status: implemented and tested; user requested continuation.** The user subsequently requested the repository refactor and further increments.

## Research and decision

[JAMB's Mathematics syllabus](https://ibass.jamb.gov.ng/static/media/MATHS%20SYLLABUS.e38b5e51e2f2c5eb7b9e.pdf) organises material into sections, topics and subordinate content; syllabus versions and rights are not established by reading it. The existing subject catalogue is a reusable classification, not an exam-specific syllabus. Model topics under subjects and subtopics under topics as a two-level, immutable-parent hierarchy. A topic has a code unique within its subject; a subtopic code is unique within its topic. Both are archived instead of deleted. This structure is not a verified or licensed syllabus and makes no claim that a topic applies to every examination associated with its subject. No academic content is seeded or imported.

## Acceptance criteria

- Add a backward-compatible migration, with restrictive foreign keys, uniqueness, status and input constraints and a downgrade that removes only the new tables.
- Provide bounded, filtered public lists; a topic is visible only when active and its subject is publicly visible, and a subtopic only when it and its topic are visible. This is catalogue discovery, not syllabus mapping.
- Authorized `catalogue.manage` staff can create, update, list and archive both levels; apply existing authentication, MFA/exemption, CSRF, audit and validation conventions.
- Test uniqueness, filtering, pagination, parent/ancestor archive behavior, access, audit, upgrade/downgrade, regression and API contracts. Record exact results and risks. Correct the pre-existing generated schema-documentation ownership gap before claiming complete documentation.

## API, security and operations

Paths use the `/api/v1` prefix. Public `GET /academic/topics` optionally filters by `subject_id`; `GET /academic/subtopics` optionally filters by `topic_id`. They return paginated `items`, `page`, `page_size` and `total`; page size is bounded to 1–100. Topics require an active subject linked through an active examination, body and country; subtopics additionally require an active parent topic. These relationships enable discovery only; they do not assert examination-specific syllabus applicability. Public reads use the existing academic rate limiter.

Staff with `catalogue.manage` may list and create through `GET`/`POST /admin/academic/topics` and `/admin/academic/subtopics`, optionally filtering the lists by the respective parent ID. Example topic: `{"subject_id":"<UUID>","code":"TOPIC","name":"Topic"}`. Example subtopic: `{"topic_id":"<UUID>","code":"SUBTOPIC","name":"Subtopic"}`. Update the name or `ACTIVE`/`ARCHIVED` status with `PATCH /admin/academic/topics/{id}` or `/admin/academic/subtopics/{id}`. Codes and parent IDs are immutable; duplicate codes within the same parent return 409, absent parents return 404, and malformed input or unknown fields return 422. Existing staff permissions, MFA/exemption and CSRF rules apply and mutations are audited. See the [OpenAPI contract](../api/openapi.json).

Migration `0022` creates `academic_topics` and `academic_subtopics`, with restrictive foreign keys and scoped unique codes. It does not seed records. Downgrade removes both tables and **all topic and subtopic data**; export data before rollback. No production migration is performed. Scoped composite unique indexes support parent/code lookups; paginated discovery also performs an exact count and may scan and sort many rows. No production load-test claim is made.

## Schema documentation repair

The schema generator's ownership map now includes academic, identity and agent tables that were previously missing. The generated schema and permission matrix have been refreshed, including the existing configurable super-admin MFA exemption. `backend/scripts/generate_docs.py` completes successfully; its ownership assertion continues to detect unmapped future models.

## Verification and files

On 2026-12-21 the following checks ran against isolated disposable PostgreSQL databases:

- `pytest -o addopts='' -q tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py tests/contract/test_openapi_contract.py`: **11 passed** after the final topic test and OpenAPI export. The prior contract also passed before export.
- `pytest -o addopts='' -q tests/security/test_permission_matrix.py tests/integration/test_catalogue_content.py tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py`: **34 passed**.
- Migration `0022` was upgraded, downgraded to `0021` and upgraded again. A synthetic existing subject and user remained; topic tables disappeared and returned. `scripts/check_migrations.py` reported models and migrations in sync.
- `ruff check app/modules/academic tests/integration/test_academic_topics.py alembic/versions/20261221_0022_academic_topics.py scripts/generate_docs.py`, `scripts/generate_docs.py`, the examination documentation link checker and `git diff --check` passed.

Changes are in `backend/app/modules/academic/{models,schemas,service,router}.py`, `backend/alembic/versions/20261221_0022_academic_topics.py`, `backend/tests/integration/test_academic_topics.py`, the permission test matrix, generated OpenAPI/schema/permission documentation, and the schema generator ownership map. No production deployment, data seeding or syllabus verification was performed.

The next solution should scope versioned, exam-specific syllabus mapping, including provenance and review, separately. Research and rights gaps remain release gates; no source content should be imported without the appropriate authorization.
