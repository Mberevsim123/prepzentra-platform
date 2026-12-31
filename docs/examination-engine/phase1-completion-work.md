# Phase 1 completion work

> **Scope updated:** The user's subsequent clarification removes institution, programme and admission eligibility from the immediate practice-product requirements. Use [practice scope](practice-scope.md) for current Phase 1 acceptance and priorities. The admission-focused analysis below is retained as historical work and is not a prerequisite for the exam-and-subject practice flow.

**Status: in progress.** On 2026-12-23 the user changed the workflow to phase-by-phase delivery and requested comprehensive Phase 1 completion before Phase 2. This authorizes addressing multiple Phase 1 gaps in this work, without implying authorization to fabricate source evidence or release unverified academic claims.

## Scope and current evidence

The [phase audit](phase0-7-status-audit.md) and [institution source inventory](nigeria-institution-sources.md) identify selected-link point-of-use validation, complex rules, verified data, student recommendations, security and deployment verification as outstanding. Existing selection metadata and current checks are in [solutions 20–22](phase1-22-combination-version-selection.md). Complete implementation must continue to use repository-only persistence, bounded queries, explicit authorisation and tests.

The official [JAMB checker](https://eligibility.jamb.gov.ng/) uses institution, programme, entry mode and qualifications. JAMB's [2027/28 application notice](https://www.jamb.gov.ng/uploads/news/4e9e0d7e-3c1c-48ad-8c50-36264d9670b0.pdf) identifies the 2027/28 cycle but does not validate every individual programme rule. The official [JAMB institution brochure](https://ibass.jamb.gov.ng/brochure-by-institution) returned only a JavaScript shell to the text reader on this review; indexed listings do not establish each current rule or permission for use. The [NUC university register](https://enuc.nuc.edu.ng/nus) and [NBTE institution register](https://www.digitalnbte.nbte.gov.ng/Public/Institutions?type=polytechnic) provide starting points, not independently verified admission rules for every programme in both cycles. Public accessibility and stored staff assertions are not proof of a licence or academic validation. The user previously stated that no permissions or designated academic reviewer were available; do not invent them.

The University of Ibadan's [social-sciences admissions page](https://socsc.ui.edu.ng/undergraduate-admissions) shows examples involving alternative qualifications, grade/sitting requirements and special considerations; the applicable cycle was not established in this review. This demonstrates that the existing one-level required/optional subject grouping is not a general representation of these rules. [WAEC's Nigeria entry guidance](https://waecnigeria.org/node/102) also distinguishes transition-year arrangements, so a blanket subject rule would be unsafe. Do not seed these examples as current verified programme data without source-cycle reconciliation and review.

The [Federal University Lokoja admission page](https://www.fulokoja.edu.ng/admissions.php?i=general-admission-requirements) identifies a 2026/27 exercise and provides programme and entry-route tables. It is a research lead, not a reconciled nationwide or 2027/28 dataset. The official [NCCE institution directory](https://ncce.gov.ng/AccreditedColleges) provides another institution-class starting point. No permission for systematic reproduction or legal conclusion is inferred, and no rules were imported from either source. Source claims, applicability, accreditation and updates must still be independently checked with JAMB and the relevant institution and reviewer.

For example, 2026/27 screening notices from [Federal University Lokoja](https://www.fulokoja.edu.ng/news-page.php?a=ful-announces-commencement-of-2026-2027-admission-screening-exercise-sets-minimum-utme-score&i=1265) and [OAUSTECH](https://oaustech.edu.ng/index.php/item/496-oaustech-2026-2027-admissions-screening-exercise-for-utme-and-direct-entry-candidates.html) distinguish selected health-related programmes from the general sitting rule. These illustrate programme-specific constraints; they do not establish rules for other institutions or 2027/28. A [UNIZIK nursing page](https://nursing.unizik.edu.ng/) labels 2027/28 admissions but does not provide enough programme-specific requirements on the retrieved page to construct a verified rule. Even for the 2026/27 examples, institutional notices must be reconciled with authoritative JAMB data and reviewed before operational use.

## Work and acceptance

1. Implement selected-link checking for an explicit offering, cycle, route and examination in the same transaction as dependency/evidence revalidation; fail closed on mismatch, absent selection or stale evidence. Keep inspection staff-only until source, rights, rules and expert gates for public recommendations are satisfied. Test exact scopes, negative states, authorisation, concurrency and database-query bounds.
2. Assess the remaining data model and discovery/recommendation gaps against official source examples. Do not infer a complete verified nationwide dataset or import copyrighted material without a verified basis. Record what is implemented and what remains blocked, with source and evidence limitations.
3. Run targeted functional, security, migration and contract regressions, document actual commands/results, and make an honest Phase 1 acceptance assessment before starting Phase 2.

## Stateless examination subject selection check

`POST /api/v1/academic/examinations/{id}/subject-selection-check` accepts one to thirty distinct subject IDs for an active examination. An authenticated, active, verified account is required, and the normal cookie CSRF/origin checks and existing request rate limiter apply. The service checks the input bound again before handing off to the repository. The repository checks the active examination and body, examination-subject links and subjects using bounded batched queries, with shared row locks retained until the request transaction ends. A missing exam returns 404, inactive or mismatched catalogue items return 409, and invalid or duplicate input returns 422.

This is stateless: it neither persists the user's selection nor establishes that the user actually registered those subjects. It is not a recommendation, official syllabus check, validation of allowed subject counts for a particular body or candidate type, or confirmation that the staff-entered catalogue is accurate. Thirty is a resource cap, not an examination rule. The existing Redis-based rate limiter is fail-open on backend failure. The response is point-in-time only; later consumers must revalidate when they act. No migration, student profile, question content, user-subject audit payload, data seeding or frontend change is introduced. This check helps support subject selection while the requirements for verified programme and career recommendations remain open.

## Selected-link scope check

`GET /api/v1/admin/academic/combination-examinations/{id}/selected-scope-check` accepts an offering ID, cycle, entry route and examination ID. It requires `academic.evidence.read` and a verified MFA session, including for super-admins. The repository guard locks the selected link, runs the existing combination/selected-requirement/evidence checks, compares the exact requested scope with the locked requirement and examination, and rechecks both evidence validity intervals at the final timestamp. It returns existing check identifiers and the time; an unselected or mismatched link and stale prerequisites return 409, a missing link returns 404, and malformed parameters return 422. Comparisons are exact, including cycle and route spelling. This is an internal staff check, not a public recommendation, independent verification or a claim of completeness of the admission rules.

The guard holds locks only in the caller's transaction and does not commit. The HTTP response is a point-in-time result and must not be reused as authorization for a later action. A future decision must call the guard and perform its own full academic, rights, privacy and publication checks within its own transaction, rechecking time and handling external side effects appropriately. No migration or data backfill is introduced by this check; rollback removes the endpoint and guard and regenerates OpenAPI.

## Verification so far

The scoped-selection and related existing link suites passed **12 tests in 58.60 seconds** before an additional boundary/MFA assertion was added. A broader regression including those added assertions passed **151 tests in 344.19 seconds**. After the stateless subject-selection endpoint was added, its focused selection, contract and permission suite passed **21 tests in 54.20 seconds** and a broader regression passed **153 tests in 331.58 seconds**. After structured rule records were added, their focused rule, subject/scope, contract and permission suite passed **26 tests in 86.98 seconds**; the broader regression then passed **158 tests in 409.12 seconds**. OpenAPI error descriptions and an additional direct CSRF/origin test were subsequently added, and the focused checks passed **27 tests in 70.49 seconds**. Migration `0038` upgraded, passed the ORM/Alembic drift check, downgraded and upgraded again on a separate disposable migration database; one existing synthetic requirement remained and the new table was empty. OpenAPI and schema references were regenerated. No production database or real student data was used.

From `backend/`, the broader run after structured rule records used the following command. The direct CSRF/origin test was added afterward and is covered by the final focused run:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_admission_rule_sets.py tests/integration/test_subject_selection_check.py \
  tests/integration/test_selected_combination_scope.py \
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

The fixture drops and recreates the selected database's public schema. Never run this against a development, staging or production database. These targeted synthetic tests do not establish production performance, source accuracy, a licence or readiness to release recommendations.

## Phase 1 acceptance assessment

**Not complete; Phase 2 has not started.** Staff can now select and revalidate a rule-set version as described in [rule selection](phase1-23-rule-selection.md). The system still does not evaluate those rules against verified grade/qualification schemes, implement institution/programme-specific student recommendations, or provide WAEC/NECO career mappings. Legacy snapshots and richer source-specific exceptions still need handling. Verified per-institution/programme rules for both requested Nigerian admission cycles, suitable usage-rights determinations and an academic reviewer remain outstanding; the prior user response indicated no permissions or reviewer were available. Subject-input privacy and retention, deployed security settings, production-sized migration/rollback and source-specific publication controls also remain open. Do not interpret test success or staff approval as closing these gaps.

The next work is to establish vetted rule semantics and schemes, connect the [internal indeterminate logic foundation](phase1-24-rule-logic.md) to trusted fact resolvers, build and test the required discovery/recommendation flows, and obtain/reconcile the relevant current sources, use rights and academic review. No transition to subscription implementation is claimed until Phase 1 can be accepted against its requested scope.

## Research and release tracking

| Scope | Source observed | Still needed before use |
| --- | --- | --- |
| Institution identity and types | JAMB IBASS, NUC, NBTE and NCCE public listings | Dated enumeration and cross-source reconciliation, not just a directory link; verify individual status and programme scope. |
| 2026/27 admissions | Federal University Lokoja's dated admissions page; UNN's advertised-course page | Verify exact programme, entry route, exercise and JAMB/institution consistency. The existing UNN inventory notes an inconsistent year reference. |
| 2027/28 admissions | JAMB's application notice establishes the cycle | Retrieve and reconcile the actual institution/programme requirements for that cycle; do not carry 2026/27 rules forward. |
| Subject and grade rules | JAMB eligibility inputs and the University of Ibadan example | Model grades, sittings, nested alternatives, waivers and route-specific qualifications; validate each configured rule against current sources and expert review. |
| WAEC/NECO | WAEC entry guidance; NECO's official SSCE information | Verify applicable country, exam series, candidate type, subject and syllabus editions; support registered subjects and separately reviewed career mappings. |
| Source rights and review | Staff evidence lifecycle and public-source research | Actual authorised use and qualified review remain unestablished; public access does not confer permission for bulk ingestion, AI use or distribution. |

The research above is an evidence inventory, not a complete Nigerian institution/programme list or a licence. No external fact has been seeded as a reviewed admission rule by this work. Privacy, publication, rights and specialist-review responsibilities remain separate from the software's internal attestation checks.

## Remaining admission-rule design requirements

The current subject-combination tables express one required group plus one optional group. They cannot represent the nested alternatives and exceptions evidenced above. Introduce a separate staff-only, versioned, bounded structured-rule record for logical groups, subject grades, qualifications, scores, sitting limits and manual review. Keep the representation as reviewed source assertions; it will not evaluate eligibility or authorize publication. Grade order and qualification equivalence must be tied to a separately verified scheme; strings must not be compared as though their order were universal. A future evaluator must fail closed or yield an explicit indeterminate result for unknown, unsupported or missing inputs, never convert them to a positive recommendation. Bound expression depth, node count and input size, validate subject references in batches, preserve reviewed versions, and test concurrency and source withdrawal. Actual cycle-specific source data and expert validation remain separate gates.

### Staff rule records

`GET /api/v1/admin/academic/admission-rule-sets` lists bounded pages, optionally filtered by requirement. `POST` creates a draft with a requirement ID, unique version, source reference and expression; `POST /{id}/approve` and `/archive` transition it. Read, submit and review use the dedicated evidence permissions and require verified MFA, including for super-admins. Draft creation requires an approved requirement and active referenced subjects; approval requires a different reviewer, a selected requirement with current attested `REFERENCE` evidence and active referenced subjects. The approval audit event records the requirement-evidence ID, not the full expression. Archive is allowed after dependencies become stale. Rule versions have no edit or restore endpoint: create another version for a correction.

Supported node shapes are `ALL`, `ANY`, `AT_LEAST`, `SUBJECT_GRADE`, `QUALIFICATION`, `MIN_SCORE`, `MAX_SITTINGS` and `MANUAL_REVIEW`. Groups are bounded to 20 children, trees to 100 nodes and eight levels; grade/qualification/score scheme labels are opaque codes rather than assumed universal scales. `MANUAL_REVIEW` preserves a condition requiring human handling rather than asserting automatic eligibility. Subject IDs are validated in batches. Repeated conditions are permitted because they can represent source assertions; the internal evaluator detects some overlapping conditions but cannot establish equivalence between different qualifications. Rules are stored as staff-entered JSONB assertions, with the parent requirement establishing the institution, programme, route and cycle; approval is not independent expert validation, a license, or proof that the cited source matches the rule. Rule selection and an internal logic evaluator exist; no production fact resolver, recommendation API or public rule endpoint is provided. Never store credentials, personal data or confidential licence documents in rule references or notes.

Application APIs do not allow modifying or deleting the rule body after creation; a direct privileged database writer can bypass that application control. Review status may become stale after evidence expiry/withdrawal or an archived parent or subject, and multiple approved versions can coexist. Migration `0039` supports selection and point-of-use checks, but a later consumer must revalidate all dependencies and rights in its own transaction and resolve unsupported or ambiguous conditions. Migration `0038` adds an initially empty table; downgrade deletes **all rule-set records**, so export and review rollback before production use. Neither migration imports real rules.

Career-based WAEC/NECO guidance additionally needs reviewed mappings with a country, examination, syllabus edition and valid interval, plus a policy for stale or absent data. The stateless selection check does not implement those mappings or record which subjects a student officially registered. Privacy and retention decisions are needed before persisting student selections or other learning-profile data.
