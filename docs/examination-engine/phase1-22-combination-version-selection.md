# Phase 1, solution 22: examination-link version selection

**Status: implemented and tested; awaiting review.** The user reviewed and approved solution 21 and requested the next task.

## Problem and research

Multiple approved versions of an examination link can exist for a single subject combination and examination. The [JAMB eligibility checker](https://eligibility.jamb.gov.ng/) requests an institution, programme, entry mode and subjects; a stored link version alone is not an eligibility decision. PostgreSQL [partial unique indexes](https://www.postgresql.org/docs/current/indexes-partial.html) can enforce at most one selected row in a defined scope, and [row locks](https://www.postgresql.org/docs/current/explicit-locking.html) coordinate competing updates. Neither establishes whether staff assertions or sources are correct.

Add staff selection and clearing for one approved link per exact `(combination_id, examination_id)`, reusing solution 21's transactional dependency/evidence guard at selection time. Different combinations can represent alternatives; this scope must not be interpreted as choosing one combination for an entire programme. Require evidence-review permission, verified MFA and a selector different from the link author. Use clear-before-replace, transactionally audit the actor and evidence IDs, and clear selection when the link is archived. Do not backfill old approvals. The existing current-check remains an independent point-in-time dependency check and does not imply selection; later consumers must separately require selection and revalidate their scope and prerequisites.

## Acceptance criteria

Add a reversible migration with existing links unselected, actor/time and approved-state checks, and a partial unique index. Return selection metadata in staff responses. Reject self-selection, stale or missing prerequisites, duplicate selections and unauthorized/MFA-exempt users; allow clearing even when dependencies expire or archive. Test different scopes, race conditions, archive, auditing and rollback, direct constraints, permissions, MFA, dependency changes, migration upgrade/downgrade, contracts and existing regressions. Preserve the marketplace and existing academic routes. Record actual results, rollback effects and limitations; do not publish recommendations or seed live data.

## Operation and limits

Staff with `academic.evidence.review` and verified MFA can call `POST /api/v1/admin/academic/combination-examinations/{id}/select` or `/clear-selection`. Missing links return 404; invalid state, stale prerequisites or a competing selected version return 409; missing authority or self-selection returns 403. The selection operation locks the approved link and performs the complete [solution 21](phase1-21-combination-revalidation.md) point-in-time check before setting it. It rechecks both evidence intervals before writing and records the selector and both evidence IDs in the same transaction. The database constraint ensures selected rows have an independent actor, timestamp and approved status; a partial unique index permits at most one selected link for an exact combination/examination pair. Concurrent attempts are serialized or rejected. Staff must clear a prior version before selecting a replacement; clearing does not depend on current evidence or active parents. Archiving the link also clears the marker.

Staff link responses include `is_selected`, `selected_by` and `selected_at`. Legacy and newly approved links remain unselected until staff act. The existing current-check is unchanged and tests dependency consistency whether or not a link is selected. A selected flag can become stale after evidence withdrawal or expiry, parent archival, requirement reselection or other changes. It does not establish academic accuracy, rights, programme eligibility, cycle applicability or fitness for publication. A future consumer must check selection, the intended scope and all prerequisites transactionally at the point of use; it must also consider time and external side effects. Different combinations in the same programme may each have their own selected link.

Migration `0037` adds selection metadata, a restrictive user foreign key, a check and a partial unique index. Existing links are initialized as unselected, with no assumptions about academic data. Downgrade removes all link selection state, though existing audit events remain; export state and review index/table locks and rolling-deployment compatibility before a production migration. No live data or production database has been inspected or modified. No new public endpoint, recommendation, content licence or release approval is implied.

## Verification

The initial selection, revalidation and examination-link suites passed **15 tests in 52.48 seconds**. The broader academic, catalogue, security and API contract regression passed **148 tests in 331.02 seconds**. A direct database independent-selector assertion and OpenAPI error descriptions were subsequently added; the focused selection, permission and contract tests then passed **20 tests in 114.36 seconds**. Tests use synthetic data and fake integrations, not official admission data or live services.

Migration `0037` upgraded, passed the ORM/Alembic drift check, downgraded to `0036` and upgraded again on a separate disposable migration database. A separate downgrade and upgrade with ten existing synthetic examination links left all ten intact and unselected. The final broad test command was:

```sh
cd backend
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_combination_version_selection.py tests/integration/test_combination_revalidation.py \
  tests/integration/test_requirement_revalidation.py tests/integration/test_requirement_selection.py \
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

The fixture drops and recreates its selected database's public schema. Use only an explicitly isolated disposable database, never a development, staging or production database. Ruff, generated schema/permission documentation and OpenAPI, local documentation links and `git diff --check` were also checked. The targeted suite is not a full production, load, legal or academic review.
