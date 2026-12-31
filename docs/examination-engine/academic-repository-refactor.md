# Academic catalogue repository refactor

**Status: implemented and tested; user requested continuation.** The user requested a separation-of-concerns refactor before proceeding to the next engine task.

## Scope and design

The academic router is responsible for HTTP validation and authorization. The service selects a fixed domain kind, validates writable field and status allowlists, and orchestrates repository calls. `repository.py` owns SQL statements, ORM reads and writes, pagination, transaction commits and rollback, and the atomic audit record written with each mutation. The existing schemas, database constraints, permission rules and API contracts remain in place. Router inputs cannot choose an ORM model or set immutable fields. Public visibility remains filtered in database queries; internal service callers must themselves enforce authorization just as callers in other modules do.

Public catalogue lists use the existing two-query pagination pattern (count and bounded page) with joins and correlated `EXISTS` predicates; association lists also check that their parent exists. They do not fetch a related row per result. Association upserts use PostgreSQL `INSERT ... ON CONFLICT ... RETURNING`, avoiding the previous extra read. Query counts are constant with respect to page size; exact counts and sort costs still depend on data volume and indexes. This is not a load-test or latency claim.

Access control continues to use the existing `catalogue.manage` permission, staff MFA policy (including the configurable super-admin exemption), browser CSRF policy, input validation, rate limiting, database constraints and audit. The shared permission is not an academic-only role: staff granted `catalogue.manage` retain its other existing privileges. Public rate limiting retains the existing Redis-outage fail-open behavior. This refactor does not introduce database credentials or guarantee database-level least-privilege grants; those are deployment responsibilities. Duplicate creation maps only PostgreSQL unique violations to the existing conflict response; unrelated integrity failures are not mislabelled as duplicate codes.

No data migration or schema change is required. Roll back application files as one unit if necessary; database content and existing APIs remain unchanged.

## Verification

On 2026-12-21, against an explicitly selected disposable PostgreSQL database, the following targeted suite passed **49 tests**:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py \
  tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py \
  tests/integration/test_academic_catalogue.py tests/contract/test_openapi_contract.py \
  tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin \
  tests/integration/test_catalogue_content.py
```

Run from `backend/`; the test fixture resets the selected database's public schema, so use only a disposable test database. The new tests check that public topic pagination uses two SELECTs for both one and ten results, internal service calls cannot assign immutable fields, and an audit-recording failure rolls back the associated catalogue write. The suite also covers archive visibility, authorization, MFA, CSRF, API compatibility and marketplace regression. Ruff and the documentation link/whitespace checker passed. No full production workload, live deployment, production database privileges or complete application test suite was verified.

Implementation files are `backend/app/modules/academic/{repository,service,router}.py` and `backend/tests/integration/test_academic_repository.py`. No production database or deployment was changed.
