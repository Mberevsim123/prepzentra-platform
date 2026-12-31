# Phase 1, solution 6: academic institutions

**Status: implemented, tested and approved.**

## Research and compatibility assessment

The existing marketplace `institutions` table is referenced by products and serves other school/material categories. It has globally unique names and slugs but no academic country, lifecycle or evidence. Reclassifying every row as an academic institution or changing its deletion behavior would risk existing marketplace functionality. [NUC](https://enuc.nuc.edu.ng/nus) provides information on Nigerian universities, and [NBTE](https://web.nbte.gov.ng/tvet%20institutions) identifies regulated technical institutions and programmes. Registers and approvals can change, and no single register establishes every institution or programme across Africa.

Introduce a separate academic institution profile with its own name, country, country-scoped immutable code, lifecycle, and staff-entered source reference. An optional one-to-one link points to an existing marketplace institution; it is not automatically inferred. To preserve the existing marketplace delete operation, deleting an otherwise unreferenced marketplace institution clears this optional link (`ON DELETE SET NULL`) and retains the academic profile and its name. It does not delete marketplace products or override their existing restrictions. The profile does not automatically follow marketplace renames; staff must maintain its academic name independently. No entries are seeded and a source reference is not accreditation proof.

Because independent verification and release gates are unresolved, academic profiles are staff-only. This does not change existing public marketplace institution endpoints. Faculties, programmes, verified accreditation, admissions rules and frontend are later tasks.

## Acceptance criteria

Provide protected and audited create, list, update and archive APIs using existing permissions, MFA/exemption and CSRF policy. Validate country and optional marketplace links, scope code uniqueness by country, bound pagination, use restrictive country foreign keys, and retain academic data on marketplace deletion. Reject unknown fields; preserve field-level allowlists in service. Add an additive migration with a documented data-loss warning on downgrade. Test marketplace compatibility including deletion, country and link behavior, uniqueness, lifecycle, authorization, audit, API contracts, migration upgrade/downgrade and existing regression; document actual results.

## API and operations

All academic institution endpoints are staff-only under `/api/v1/admin/academic/institutions` and require the existing `catalogue.manage` permission, with its applicable MFA, configurable super-admin exemption and CSRF controls. `GET` returns a bounded page and optionally filters by `country_id`. `POST` accepts `country_id`, `code`, `name`, `source_reference` and an optional `marketplace_institution_id`; the country must be active and the marketplace institution, if given, must exist. The source is a staff-supplied reference and is not fetched or verified. Keep confidential evidence and credentials out of this field.

`PATCH /{id}` allows `name`, `source_reference`, `ACTIVE`/`ARCHIVED` status and the optional marketplace link. Set the link to `null` to unlink, or to another existing marketplace ID to relink; country and code are immutable. Invalid inputs return 422, missing references 404, and a duplicate country/code or marketplace link 409. Code uniqueness is per country; the optional marketplace link is unique across academic profiles. Creation and update are audited. Marketplace deletion already emits its own catalogue audit event; the database's automatic link clearing does not emit a separate academic update event or update the profile timestamp.

The public marketplace `/institutions` endpoint remains unchanged. No public academic institution endpoint exists: `ACTIVE` is a catalogue lifecycle value, **not** an accreditation or verification claim. A country may be archived after profile creation without changing the profile status. Staff must maintain academic names independently from marketplace names and verify evidence and the country state before any future publication.

Migration `0024` adds only `academic_institutions`. It starts empty and does not modify marketplace records. The country FK restricts deletion, and the optional marketplace FK clears the link on marketplace deletion. Downgrade drops the academic profile table and all profiles: export data first. Pagination uses the existing count-plus-page pattern; filtered lookup uses a country/code index, while sorting and exact counts can scan many rows. Concurrent links are serialized by locking the marketplace record and enforced unique by PostgreSQL; no production load-test claim is made.

## Verification and files

On 2026-12-22, using isolated disposable PostgreSQL databases:

- Before the final product-in-use assertion, the targeted academic, marketplace, contract and security suite passed **63 tests**: `pytest -o addopts='' -q tests/integration/test_academic_institutions.py tests/integration/test_academic_syllabus.py tests/integration/test_academic_repository.py tests/integration/test_academic_topics.py tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py tests/integration/test_academic_catalogue.py tests/integration/test_admin_deletes.py tests/integration/test_catalogue_content.py tests/contract/test_openapi_contract.py tests/security/test_permission_matrix.py tests/security/test_auth_security.py::test_cookie_session_requires_csrf_and_origin`.
- After that assertion was added, `pytest -o addopts='' -q tests/integration/test_academic_institutions.py tests/integration/test_admin_deletes.py tests/contract/test_openapi_contract.py` passed **15 tests**. Tests cover the marketplace product deletion guard, unlink-on-delete, country-scoped uniqueness, concurrent link attempts, permissions, audit rollback and constant list-query counts from one to ten results.
- Migration `0024` was upgraded, downgraded to `0023`, then upgraded again. An existing synthetic marketplace institution, academic subject and user survived; the new table disappeared and returned. `scripts/check_migrations.py` found no model drift.
- Ruff, `git diff --check`, the examination documentation link checker, schema generation and OpenAPI export passed. There was no production migration, seed, deployment or external accreditation verification.

Implementation lives in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, migration `backend/alembic/versions/20261222_0024_academic_institutions.py`, integration tests `backend/tests/integration/test_academic_institutions.py`, and generated API/schema documentation. Run tests with a disposable `TEST_DATABASE_URL`: the fixture resets its public schema.

The proposed next increment is faculty or academic-unit classification scoped to academic institutions, with provenance and programme compatibility researched separately after review. Programme and admissions rules remain future work.
