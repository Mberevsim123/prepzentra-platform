# Review of examination-engine work through Phase 1-07

Review date: 2026-12-22. The user approved academic units and asked for a review before further work. This review covers the agreed incremental solutions, not completion of Phase 1, production acceptance, or the whole examination engine.

| Increment | Evidence and scope | Review outcome |
| --- | --- | --- |
| 1. Countries and examination bodies | [Solution 1](phase1-01-country-bodies.md), migration 0019, `test_academic_catalogue.py` | Implemented and tested; shape validation is not proof of an assigned country code. |
| 2. Examinations | [Solution 2](phase1-02-examinations.md), migration 0020, `test_academic_examinations.py` | Implemented, tested and approved; active public visibility depends on the authority and country chain. |
| 3. Subjects and examination associations | [Solution 3](phase1-03-subjects.md), migration 0021, `test_academic_subjects.py` | Implemented and tested; user requested continuation. Associations do not establish syllabus equivalence. |
| 4. Topics and subtopics | [Solution 4](phase1-04-topics.md), migration 0022, `test_academic_topics.py` | Implemented and tested; user requested continuation. Classifications are not verified syllabuses. |
| Academic repository refactor | [Refactor record](academic-repository-refactor.md), `test_academic_repository.py` | Implemented and tested; user requested continuation. SQL and persistence live in the repository; authorization remains at the API boundary. |
| 5. Syllabus versions and topic mapping | [Solution 5](phase1-05-syllabus-mapping.md), migration 0023, `test_academic_syllabus.py` | Implemented, tested and approved for its staff-only scope. Topic names and statuses are not immutable snapshots. |
| 6. Academic institutions | [Solution 6](phase1-06-institutions.md), migration 0024, `test_academic_institutions.py` | Implemented, tested and approved for staff-only profiles; marketplace institutions remain separate. |
| 7. Academic units | [Solution 7](phase1-07-academic-units.md), migration 0025, `test_academic_units.py` | Implemented, tested and approved for flat, staff-only unit classification. |

The per-solution records contain acceptance criteria, source references, APIs, security boundaries, prior upgrade/downgrade evidence and rollback consequences. Migrations and application files are present in the working tree; they have not been deployed by this work. No academic data was seeded or independently verified, so successful tests do not establish real-world catalogue coverage.

## Remaining work and limitations

The original prompt requires academic programmes, institution- and programme-specific admission requirements and subject combinations, as well as the rest of the examination engine. They have not been implemented. Flat units do not represent college/faculty hierarchies; syllabus mappings do not snapshot topic content. Future consumers must revalidate parent status and rights, and establish the versioning needed for historical records. Current source references are staff assertions rather than proof of authenticity, licence, accreditation or academic accuracy.

Phase 0 research and release gates remain open, including the authenticated five-to-ten-year historical-question inventory, rights and specialist review. Threat-model mitigations, privacy and other security controls for future features, financial decisions and compatibility proof are also not complete. See the [backlog](backlog.md), [research coverage](research-coverage.md), [rights register](rights-register.md), [threat model](threat-model.md) and [architecture validation](architecture-validation.md). The shared `catalogue.manage` permission, existing configurable super-admin MFA exemption and Redis-outage fail-open rate limiting remain known limitations. These require decisions and appropriate validation before release; this review does not silently change existing policy.

No full-suite, production load, production database permissions, real source verification, deployment or end-to-end release acceptance is claimed. The individual increment documentation records earlier disposable-database migration downgrade/upgrade checks; this review's model-drift check is not a new rollback test. Never run the pytest command against a non-disposable database: the test fixture drops its public schema.

## Verification in this review

The regression command below passed **69 tests in 137.88 seconds** against the isolated disposable PostgreSQL database. The suite targets the academic increments, marketplace regressions, permissions, CSRF and OpenAPI contract, rather than the entire product.

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_academic_units.py tests/integration/test_academic_institutions.py \
  tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py \
  tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py \
  tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py \
  tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py \
  tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py \
  tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

Against a separate disposable migration database, `scripts/check_migrations.py` reported no model/migration drift. Ruff passed for academic implementation, academic tests, migrations 0019–0025 and the documentation generator. The documentation checker verifies local links and whitespace only; it does not validate the truth of claims or external links. Tracker entries and historical-review context were updated to reflect the user's continuation and approval without implying completion of the remaining phases.
