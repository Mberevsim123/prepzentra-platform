# Phase 1, solution 12: examination-specific combination links

**Status: implemented, tested and approved.**

## Research and decision

JAMB's [eligibility checker](https://eligibility.jamb.gov.ng/) distinguishes UTME combinations from O-level and A-level qualifications. Its [IBASS manual](https://www.jamb.gov.ng/Speeches-Presentation/CAPS_and_IBASS_manuals.pdf#page=34) describes examination-specific required and alternative subjects. The [JAMB bulletin](https://www.jamb.gov.ng/uploads/bulletins/acda093c-80ff-4de6-b5d9-0eb7377325dd.pdf#page=6) stresses current institution-specific requirements. Source availability does not establish licensing or accuracy.

Introduce a separately reviewed, staff-only, versioned link between an approved combination and an examination. At creation and approval the combination and its admission requirement must be approved, the examination and every subject must be active, and each member must have an active association to that examination. Source and rights references are unverified staff assertions. Different links may connect a combination to different examinations; a version code permits corrections without mutating historical records. Existing combinations remain unchanged and are not automatically linked.

This checks catalogue consistency only. It does not verify examination-body/country status, current source, provenance, licensing, programme accreditation, examination-year applicability, correct JAMB counts, academic accuracy or the admission route's compatibility with an examination. Parent and association states can change later. No link, even if approved, is authorization for publication, recommendation or eligibility decisions. No content or data is seeded.

## Acceptance criteria

Add a non-destructive migration with restrictive foreign keys, scoped unique version and review constraints. Provide bounded staff-only list, create, approve and archive APIs; require an independent reviewer, strict input, transactional audit and existing permissions, MFA/exemption and CSRF. Lock and recheck relevant parent and examination-subject rows to serialize concurrent archival; avoid N+1 queries. Test approved/unapproved dependencies, missing/inactive examination associations and subjects, duplicates, permission/MFA, independent review, race conditions, audit rollback, fixed list query counts, migration, contract and existing academic/marketplace regressions. Record actual outcomes and rollback limitations.

## API and controls

`GET /api/v1/admin/academic/combination-examinations` returns bounded staff pages, optionally filtered by `combination_id` and `examination_id`. `POST` accepts both IDs, `version`, `source_reference` and `rights_reference`. A link begins in `DRAFT`, with immutable content. A different permission-holder can `POST /{id}/approve`; approved links can be archived using `POST /{id}/archive`. There is no restore or edit operation: create another version to correct a record. Uniqueness is scoped to combination, examination and version; version strings are case-sensitive and multiple approved versions may exist. The application does not choose a current version. Missing combination or examination returns 404; invalid dependencies, duplicates and invalid transitions return 409; self-review returns 403; invalid fields return 422.

The shared `catalogue.manage` permission, existing MFA policy including the configurable super-admin exemption, CSRF and transactional audit apply. The permission is not academic-specific. Store neither confidential evidence nor credentials in reference fields. Both references are unverified staff assertions. The independent review is an internal attestation, not proof of qualifications, authenticity, rights or legal permission to publish.

Creation and approval lock the combination, requirement, examination, relevant examination-subject associations and subjects in a consistent order; approval first locks its link. Membership validity and active subject/association state are checked in bounded batches, not one query per subject. The list uses a count and page query rather than one query per row. Exact counts, sorting and offsets can still grow with data. Association, subject or parent archival after approval does not cascade to the link; any future consumer must revalidate them, body/country and offering/institution state, current version, rights, source and academic correctness. Direct database modification can bypass API review and consistency checks. No production-load claim is made.

Migration `0030` adds one initially empty table. Existing combinations are left unchanged and unlinked. Downgrade removes the table and **all examination link data**; export it first. No production database, seed data, source verification or deployment was involved.

## Verification

The final targeted academic, contract, permission, CSRF and marketplace regression suite passed **98 tests in 165.08 seconds** on a disposable database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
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

On 2026-12-22 the focused examination-link tests passed **6 tests in 18.91 seconds** on a disposable database before two additional draft/missing-combination assertions were added. They cover validation, absent and archived subject associations, permissions and MFA, independent review, association archive races during creation and approval, audit rollback and constant query counts for one and ten links. The migration upgraded, passed `scripts/check_migrations.py`, downgraded to `0029` and upgraded again on a separate disposable database. A repeat rollback and upgrade preserved synthetic combination, member and admission requirement records. Ruff passed for the academic module, new tests and migration and documentation generator; schema and OpenAPI were regenerated. The test fixture drops the selected database's public schema: use only a disposable `TEST_DATABASE_URL`.

Implementation is in `backend/app/modules/academic/{models,schemas,repository,service,router}.py`, `backend/alembic/versions/20261222_0030_combination_examinations.py` and `backend/tests/integration/test_combination_examinations.py`. Verified current rules, complex combinations, source rights and public eligibility/recommendation workflows remain future work.
