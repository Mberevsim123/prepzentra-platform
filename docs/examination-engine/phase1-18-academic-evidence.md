# Phase 1, solution 18: academic source and rights evidence

**Status: implemented, tested and approved; remaining Phase 1 work continues.** The user requested closure of Phase 1 gaps before Phase 2. This increment does not by itself close the research, verified data, recommendation or production readiness gaps.

## Research and decision

The [Nigerian Copyright Act](https://www.copyright.gov.ng/CopyrightAct/CopyrightAct2023FinalPublication1.pdf#page=22) distinguishes controlled acts, duration and geographic scope; access to material alone does not establish a licence. [JAMB's eligibility checker](https://eligibility.jamb.gov.ng/) distinguishes institution, programme, entry mode and subject selections. The system must not infer rights or academic correctness from a URL or an approval flag. [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html) support serializing review and withdrawal.

Add a staff-only evidence record bound to exactly one syllabus version, admission requirement or examination-combination link, with one asserted permitted use, rights-holder and non-confidential evidence reference, territory and explicit validity interval. An independent reviewer can attest after submission; an authorized reviewer can withdraw it. Records are immutable through the API except for those transitions. Distinct read, submit and review permissions reduce access; all transitions and creation are audited atomically. Approval is an internal attestation, not independent legal validation or proof of ownership. Existing references remain unchanged and are not automatically converted into approved evidence. Do not store licence documents, credentials or personal information in these fields; do not fetch URLs or ingest source content.

## Acceptance criteria

Add an additive, reversible migration and strict database and API constraints for exactly one target, bounded references, explicit permitted use and time interval, status and separate reviewers. Add bounded staff-only list/create/attest/withdraw APIs with dedicated permissions, existing MFA/CSRF, row-locked transitions, atomic audit and repository-only data operations. Prevent self-review and expired attestation; time is evaluated using timezone-aware UTC. No public route or automatic content/publication grant. Preserve existing workflows and grant no rights to legacy records. Test permissions, role separation, MFA, bad targets, use/interval validation, independent review, expiry, concurrent review/withdrawal, audit rollback, bounded queries, migration, contracts and existing regressions. Document exact results and migration rollback effects.

## Operation and controls

`GET /api/v1/admin/academic/evidence` returns bounded staff pages. `POST` creates an immutable draft tied to exactly one syllabus version, admission requirement or examination-combination link. One record covers one asserted use (`REFERENCE`, `REPRODUCE`, `DISTRIBUTE`, `ADAPT` or `AI_PROCESS`) in an explicitly named territory for a timezone-aware validity interval. It includes the asserted rights holder, source and evidence identifiers. Do not enter personal information, confidential contracts, credentials or signed URLs. The application neither fetches those identifiers nor validates them against the referenced record or a rights holder.

The publisher role receives `academic.evidence.read` and `.submit`; the administrator role receives `.read` and `.review`; the super-admin role receives all three. These grants are explicit and may be adjusted through the existing role model. A different user with review permission may `POST /{id}/attest`, unless the interval has already expired. Future-dated assertions may be attested but are not yet in effect. An authorized reviewer may `POST /{id}/withdraw`; withdrawn records cannot be restored or edited through the API. Creation, attestation and withdrawal are transactionally audited without copying evidence identifiers into the audit details. Staff who have both permissions still cannot attest their own submissions. The existing `roles.assign` authority and direct database administrators can change privileges, so role separation is not independent organizational governance.

All evidence routes require a session with an enrolled, verified MFA factor even when the general super-admin exemption is enabled; cookie CSRF/origin protections continue to apply. The database checks target exclusivity, allowed uses, nonblank identifiers, temporal ordering and review-state structure. The application serializes transitions using a row lock. Direct database writers with sufficient privilege can still alter evidence; application immutability is not a database trigger or legal guarantee. Evidence text, reviewer identity and target are staff assertions, not verified ownership, academic accuracy or proof of valid permission. A current, attested record is not by itself authorization to publish, train AI, redistribute or make an eligibility decision. Existing approvals, APIs and public classification discovery are not gated by this increment, and no approved evidence is backfilled.

An internal `lock_current_evidence` service fails closed unless an attested record matches the exact target, use and territory and is within its validity interval. It rechecks the timestamp after acquiring a row lock, refreshing an already-loaded ORM object, and holds the lock until the caller's transaction ends so withdrawal cannot commit concurrently. A caller must use the check and any dependent database write in the same transaction, consider expiry during a long-running transaction and recheck before later or external actions. Matching an attestation does not establish source authenticity, legal rights or expert approval. [Solution 19](phase1-19-requirement-selection.md) subsequently added a staff selection caller; future consumers must explicitly perform the appropriate checks and apply their own authority, content and publication controls. It is not a public API or a complete authorization decision.

List operations use a count and bounded page query; creation looks up exactly one target; transition locks one evidence row. There is no per-result database query. Pagination, indexes and offset/count costs still scale with the data. No production load claim is made. The [Nigerian institution source inventory](nigeria-institution-sources.md) records public starting points, not complete or verified institution/programme coverage.

Migration `0035` creates an initially empty evidence table and three new permissions with role grants. It leaves existing academic records untouched and makes no rights assertions. Downgrading deletes **all evidence records and these permissions and grants**; export evidence and plan permission rollback first. The migration was tested only on isolated synthetic databases, not against production data or a rolling deployment.

## Verification

The focused evidence suite passed **10 tests in 24.54 seconds**, covering each target type, exact use and territory matching, expiry including a post-lock check, absent/draft/future/withdrawn records, review separation, MFA including the super-admin exemption, permissions, concurrent attestation and withdrawal, audit rollback and constant list query counts. The final academic, marketplace, permission, CSRF and API contract regression suite passed **130 tests in 258.84 seconds** using a disposable PostgreSQL database:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_academic_evidence.py tests/integration/test_combination_dependency_inspection.py \
  tests/integration/test_examination_levels.py tests/integration/test_combination_snapshots.py \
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

The test fixture drops its selected database's public schema: never use a development, staging or production `TEST_DATABASE_URL`. Migration `0035` upgraded, passed model drift checks, downgraded to `0034` and upgraded again on a separate disposable database; two existing synthetic examinations and a subject combination remained present and all three new permission rows were present after re-upgrade. Ruff, schema and permission documentation generation, OpenAPI export, local documentation links and whitespace checks passed. These checks do not establish production load, operational configuration, the authenticity of any record or live licence rights.
