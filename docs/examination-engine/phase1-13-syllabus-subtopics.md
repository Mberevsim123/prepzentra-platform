# Phase 1, solution 13: versioned syllabus subtopic mapping

**Status: implemented, tested and approved.**

## Research and decision

[JAMB's Mathematics syllabus](https://ibass.jamb.gov.ng/static/media/MATHS%20SYLLABUS.e38b5e51e2f2c5eb7b9e.pdf#page=2) shows topics with subordinate content. The approved syllabus model maps topic IDs but cannot express which subtopics apply to a version. Add optional staff-managed subtopic mappings under an already mapped topic, preserving existing topic-only syllabuses and allowing partial mapping without asserting completeness. A subtopic must belong to that mapped topic. An independent reviewer approves the syllabus as a whole; draft author-only editing and approved immutability remain in effect.

This stores IDs, not source text or immutable snapshots; source and rights references remain unverified staff assertions. Names and active statuses can change later, approval does not prove specialist expertise or publication rights, and future consumers must revalidate dependencies and rights. No source content, real classifications or question data is imported; there is no public syllabus endpoint.

## Acceptance criteria

Add a backward-compatible migration enforcing same-topic and mapped-parent references and unique subtopic membership. Add bounded staff-only list and draft author-only add/remove APIs. Deleting a mapped topic with subtopics must return a controlled conflict until they are removed. Approval must reject archived mapped subtopics and serialize against edits and topic/subtopic archive operations, while preserving existing topic-only workflow. Apply existing permission, MFA/exemption, CSRF and atomic audit; keep persistence in the repository and avoid N+1 queries. Test mismatched and missing parents, lifecycle and access, concurrent archive/edit/approval, rollback, migration upgrade/downgrade, API contract and academic/marketplace regressions. Record actual results and limits.

## API and operational behavior

Authorized staff can `GET /api/v1/admin/academic/syllabus-versions/{syllabus_id}/subtopics`, optionally filtering by `topic_id`, with bounded pagination. The draft author can `PUT` or `DELETE /api/v1/admin/academic/syllabus-versions/{syllabus_id}/topics/{topic_id}/subtopics/{subtopic_id}`. Both operations are idempotent for an existing valid parent, and the topic must already be mapped to the syllabus. The subtopic must belong to that topic; adding requires both to be active. Remove mapped subtopics before removing their topic, otherwise the topic removal returns 409. Missing or mismatched parents return 404; invalid lifecycle or archived additions return 409; non-author editing returns 403. Approved or archived versions cannot be modified through the API. Existing topic-only drafts may still be approved.

The existing shared `catalogue.manage` permission, MFA policy including the configurable super-admin exemption, CSRF and transactional audit apply. This is not an academic-specific permission. A syllabus author and a different authorized reviewer remain required; the application does not establish their academic expertise or verify source rights. No public endpoint exists. Database composite foreign keys enforce that each subtopic belongs to the mapped parent topic; the primary key prevents duplicate mapping. The service checks lifecycle and authorization, while direct database access can bypass those application rules.

The syllabus row serializes edits and approval. Approval locks all mapped topics followed by mapped subtopics in ID order and rejects archived items; these locks serialize with their existing archive operations. Existing examination/subject association locking remains, but examination body and country status are not locked: parent statuses, names and mappings may change after approval, so future consumers must revalidate the full chain and establish immutable content snapshots, current provenance and rights. Bounded listing uses a parent lookup, count and page query without per-result lookups. Approval loads all mapped topic and subtopic rows to lock them, so time, memory and contention grow with mapping size. Exact counts and offsets also grow with data. No production load-test claim is made.

Migration `0031` adds one initially empty mapping table and a composite unique constraint to existing subtopics. A populated subtopic table requires an index build and locking; assess production-sized migration duration before deployment. Downgrade drops the mapping table and **all syllabus subtopic mappings** and removes the added constraint; export mappings first. No production migration, seeding, source verification or publication was performed.

## Verification

The final academic, permission, CSRF, API contract and marketplace regression suite passed **104 tests in 234.83 seconds** on a disposable database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

On 2026-12-22 the focused subtopic and existing syllabus tests passed **10 tests in 32.74 seconds** on a disposable database. They cover correct and mismatched parents, database enforcement, author and reviewer controls, archived dependencies, topic-only compatibility, concurrent approval versus edit or topic/subtopic archive, audit rollback and list-query counts for one and ten mappings. Migration `0031` upgraded, passed `scripts/check_migrations.py`, downgraded to `0030` and upgraded again on a separate disposable database; a second rollback and upgrade preserved synthetic subtopic, topic and subject records. Schema and OpenAPI docs were regenerated. The test fixture drops the selected database's public schema, so use only a disposable `TEST_DATABASE_URL`.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0031_syllabus_subtopics.py` and `backend/tests/integration/test_syllabus_subtopics.py`. Verified syllabuses, source rights, snapshots, public distribution and question content remain future work.
