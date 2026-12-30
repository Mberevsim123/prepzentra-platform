# Phase 1, solution 5: versioned syllabus mapping

**Status: implemented, tested and approved.**

## Research, scope and decision

[JAMB](https://www.jamb.gov.ng/) directs candidates to subject syllabuses, and [WAEC](https://waecnigeria.org/node/30) describes making syllabuses available to candidates. Public availability alone does not establish redistribution or adaptation rights; see the [rights register](rights-register.md). Subject/topic classifications are reusable and do not themselves establish exam alignment.

Add a staff-only version record scoped to an existing examination/subject association and a mapping to existing topics. Store a source reference and an internal rights-evidence reference, not copyrighted syllabus text or uploaded documents. Draft mapping may be modified; approval requires a different authorized staff member and at least one topic. Approved mappings are immutable and may be archived; corrections require a new version. Neither a URL nor staff attestation proves authenticity or grants a licence. No public endpoint, ingestion, seeding, question generation or claim of external accreditation is included. Rights, privacy and specialist-review gates remain open.

## Acceptance

Add a non-destructive migration, database uniqueness and referential constraints, strict bounded schemas, staff permission/MFA/CSRF checks, transactional audit, row-locked lifecycle and mapping updates, and rejection of cross-subject topics or incompatible examination/subject links. Verify duplicate versions, invalid transitions and self-review, access denial, audit, migration upgrade/downgrade, concurrency-related locking, pagination, existing contracts and regression. Follow the existing academic repository/service separation. Record exact test results and rollback limits.

## API and workflow

All endpoints are staff-only under `/api/v1/admin/academic`, requiring the existing `catalogue.manage` permission and its applicable MFA and CSRF rules. This is a shared catalogue permission, not a separate academic-only privilege; the existing configurable super-admin MFA exemption remains in effect. `GET /syllabus-versions` returns a bounded page and may filter `examination_id` and `subject_id`. `POST /syllabus-versions` accepts those IDs plus nonblank `version`, `source_reference` and `rights_reference`; the examination/subject link must exist and be active. The source and rights references are text identifiers only: store evidence in approved access-controlled storage, and never put credentials or confidential contracts in these fields. The service does not retrieve URLs or check provenance or rights.

The creator can `PUT` or `DELETE /syllabus-versions/{id}/topics/{topic_id}` while the version is a draft. Topic IDs must belong to the same subject; adding an archived topic is rejected. `GET /syllabus-versions/{id}/topics` lists mappings. A different staff member may `POST /syllabus-versions/{id}/approve` only while the draft has at least one active topic and the examination, subject and association chain is active. After approval the mapping cannot be changed through the API. `POST /syllabus-versions/{id}/archive` archives an approved version. Metadata cannot be edited and drafts cannot be deleted; correcting draft metadata requires a new version. Duplicated versions and invalid transitions return 409; self-review or another staff member editing the draft returns 403. Errors and bounded request/response schemas are documented in the [OpenAPI contract](../api/openapi.json).

The version row is locked for each mapping or lifecycle change so approval and editing serialize; creation and approval also lock the examination/subject association while checking it. PostgreSQL foreign keys preserve the examination/subject and topic references; uniqueness prevents duplicate versions and mappings. Mutations and review are audited in the same transaction. These application checks do not protect against an administrator directly modifying the database. The mapping records stable topic IDs, **not snapshots of topic names or statuses**: those can change later. Future consumers must revalidate active dependencies and introduce immutable content snapshots and appropriate rights checks before relying on an approved version. Approval is an internal attestation by a different permission-holder; the system does not verify their subject expertise, rights, accuracy or authority to publish.

Migration `0023` adds `academic_syllabus_versions` and `academic_syllabus_topics`. Its downgrade drops both tables and all their data; export records before rollback. The migration seeds nothing. Paginated listing performs one count and one bounded page query, plus separate bounded/constant queries for lifecycle actions; no N+1 result loading is used. No production load-test claim is made.

## Verification and files

On 2026-12-21, using isolated disposable PostgreSQL databases:

- Before the final association-locking change, `pytest -o addopts='' -q tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin tests/integration/test_catalogue_content.py` passed **52 tests**.
- After that change and adding the audit-failure test, `pytest -o addopts='' -q tests/integration/test_academic_syllabus.py tests/contract/test_openapi_contract.py` passed **9 tests**. These include concurrent approval versus editing, separate-reviewer enforcement, archived dependencies, cross-subject rejection and audit rollback.
- Migration `0023` was upgraded, downgraded to `0022`, and upgraded again, preserving existing synthetic user and subject records. `scripts/check_migrations.py` found no model/migration drift.
- Ruff, `git diff --check`, the documentation link checker, the schema generator and OpenAPI export completed successfully. No production database, deployment, live rights verification or load test was involved.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261221_0023_syllabus_mapping.py`, integration tests `backend/tests/integration/test_academic_syllabus.py`, and generated API and schema documentation. Tests must use a disposable `TEST_DATABASE_URL`: the fixture resets its public schema.

The proposed next increment is the academic institution model and its compatibility with the existing marketplace institution catalogue, researched and scoped separately after review. Faculties, programmes and admission requirements remain future work.
