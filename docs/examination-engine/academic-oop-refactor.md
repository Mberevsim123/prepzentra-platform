# Academic module responsibility refactor

The academic module uses classes for domain models, schemas, services, repositories and its route handlers. Staff HTTP routes are registered from `administration/academic_router.py`; public routes remain in `academic/router.py`. Existing endpoint paths, permissions and response schemas are retained. The service module retains bound-method aliases for existing internal callers.

The service layer validates input and applies academic lifecycle, independent-review, selection, evidence and eligibility policies. `AcademicRevalidationService` rechecks selected requirements and combinations and evidence expiry while the repository retains the corresponding database row locks. Missing-record decisions also live in services. Repositories issue database reads and writes, maintain ordering and batching, record audit events in the mutation transaction, and translate unique-constraint violations into the existing conflict responses. Review services receive repository dependencies; the revalidation repository is supplied with the academic repository it uses for shared locked reads. No database migration is required.

Lock acquisition order, conditional fail-fast checks, evidence rechecks after lock acquisition, transaction boundaries and batch inserts remain important parts of the contract. The API permission checks, independent reviewer requirement, MFA and CSRF controls continue to apply; these checks do not establish rights to use examination material or the accuracy of configured sources.

The catalogue module has repository classes but also uses module-level services and routes. Administration likewise contains function-based operations. Those modules were inspected for context; the stricter class and responsibility refactor recorded here covers the academic module and its administration routes, not a redesign of all other modules.

## Verification

A targeted suite passed 58 evidence, requirement, combination, contract and permission tests after moving revalidation into a service. The broader academic, marketplace, contract and security regression passed **162 tests** against a disposable PostgreSQL database after the service and repository separation. A subsequent focused run passed **32 tests** after the final scope validation and dependency changes. New unit checks cover rejection of invalid evidence scope before database access and expiry during lock acquisition. These test sets overlap. The full application test suite, production-sized performance and deployed infrastructure were not validated by this refactor.

The broad suite was run from `backend/` with the following command. Its fixture recreates the configured database schema, so the URL must identify a disposable test database; do not use a development, staging or production database.

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55449/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/unit/test_academic_review_services.py tests/integration/test_academic*.py \
  tests/integration/test_admission*.py tests/integration/test_combination*.py \
  tests/integration/test_examination_levels.py tests/integration/test_programme_offerings.py \
  tests/integration/test_requirement*.py tests/integration/test_selected_combination_scope.py \
  tests/integration/test_subject*.py tests/integration/test_syllabus*.py \
  tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py \
  tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py \
  tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin
```

The prior Phase 1 acceptance gaps in `phase1-completion-work.md` remain separate from this code refactor; completion of this refactor does not establish rights, source accuracy, academic review or readiness for Phase 2.
