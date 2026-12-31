# Examination practice: clarified scope and implementation path

## Product outcome

An authenticated student subscribes, chooses an examination and one of its subjects, and starts practice. The system presents one objective question with options A–D. The student submits one choice; the server evaluates it, reports correct or incorrect, and returns the correct option and explanation. The student proceeds through a defined session sequence. The same interaction supports JAMB, WAEC and NECO. A student may practise multiple subjects separately. The system must not require an institution, programme, admission eligibility or a field of study to select a subject or start practice.

Keep the existing PDF marketplace and its individual purchase entitlements separate from examination subscriptions. Reuse authentication, payment, receipts, audit and security mechanisms where appropriate. Do not show a correct answer or explanation in the question response before an answer is submitted. Server-side grading, duplicate submission handling, per-user authorization and subscription entitlement checks belong in the practice implementation.

Authentic historical questions need a verified source, accurate provenance and authorization for the intended use. System-generated questions are original practice material and must not be represented as authentic past papers. Academic validation and content rights are release gates for the relevant questions, not a reason to require students to provide admission information.

## Phase 1: catalogue needed by practice

- Provide configurable examination bodies, examinations and subjects, with subject-to-examination associations, active-state filtering and bounded discovery.
- Support topic, subtopic and syllabus classification for future question organization; do not claim that a catalogue record proves official syllabus accuracy or content rights.
- Verify that the student-facing selection path requires no institution, programme or admission rule, that a subject can be reused across examinations, and that unavailable or archived associations fail closed.
- Keep the existing admin protections, data constraints, migrations and repository/service separation. Document configuration, test results and outstanding operational work. No automatic claim is made that production contains configured exams, subjects or licensed questions.

The models, administration and public discovery endpoints already exist. `GET /api/v1/academic/examinations` lists active examinations; `GET /api/v1/academic/subjects?examination_id=<id>` lists active associated subjects; the authenticated subject-selection check validates a selection without storing it. Staff must configure an active country, body/country association, examination, subjects and examination/subject links. No nationwide examination/subject seed, student selection persistence, content, subscription, questions or practice session is supplied by these endpoints. The checks validate configured records, not an official registration or an authoritative subject list. Authentication currently requires an active, verified account for the selection check.

### Configure a catalogue

Authorized staff can use these existing API operations (all paths begin with `/api/v1`). Check existing records first; do not create duplicates. Staff operations require `catalogue.manage` and the applicable staff MFA and browser CSRF controls. Codes below are illustrative configuration values, not claims that a subject is offered in a particular current exam series.

1. Create or find a country using `POST /admin/academic/countries`, for example `{"code":"NG","name":"Nigeria"}`.
2. Create or find an exam body using `POST /admin/academic/examination-bodies`, for example `{"code":"EXAMPLE","name":"Example body"}`. Link it to the country with `PUT /admin/academic/examination-bodies/{body_id}/countries/{country_id}` and `{"status":"ACTIVE"}`.
3. Create its examination with `POST /admin/academic/examinations` and `{"body_id":"<body_id>","code":"EXAMPLE-EXAM","name":"Example examination"}`.
4. Create or find a subject using `POST /admin/academic/subjects`, for example `{"code":"MATHEMATICS","name":"Mathematics"}`. Associate it with an examination using `PUT /admin/academic/examinations/{exam_id}/subjects/{subject_id}` and `{"status":"ACTIVE"}`. Reuse the same subject record for other applicable examinations.
5. Verify the examination and its subjects appear on the public discovery endpoints. A signed-in, active verified user can submit `{"subject_ids":["<subject_id>"]}` to `POST /academic/examinations/{exam_id}/subject-selection-check`. This only checks configured associations; it does not start practice or record an official exam registration.

Verify real exam names and current subject associations before configuration. Archiving an ancestor or association hides it from public discovery. These operations do not import questions, create subscriptions, or verify source rights.

Institution, programme, admission-rule and eligibility structures already implemented remain in the working tree for compatibility and review. They are not on the critical path for this product. Do not remove or migrate their potentially persisted data without a separate impact assessment.

## Remaining phases

1. Finish and verify the focused catalogue and document how administrators configure exam and subject records. Record unresolved content and operational prerequisites without treating admission research as a blocker.
2. Implement prepaid subscription plans, server-verified purchase and separate exam entitlements using the existing financial controls. Test payment idempotency, activation, expiry, revocation and separation from PDF access.
3. Build a question bank organized by examination and subject, with four distinct options, one correct answer, explanation, provenance, rights, review and publication state. Implement controlled original-question generation and validation; do not mislabel generated questions as historical questions.
4. Build subscription-gated, ordered practice sessions, server-side answer evaluation, immediate feedback, resumption and progress; use atomic/idempotent submission handling. Apply selection rules without exposing answers early.
5. Complete worker reliability, security, performance, user interface and end-to-end verification in the existing phase order. Release only with verified content rights, academic quality and operational safeguards.

The catalogue is a foundation, not proof the end-to-end experience exists. Phase 2 has begun with [staff-only plans](phase2-01-plan-drafts.md) and [independent review](phase2-02-plan-review.md); purchase and access remain unimplemented. Production deployment, configured catalogue data and licensed content have not been verified.

## Focused Phase 1 verification

The catalogue foundation meets the focused software checks above: it permits multiple configured exams to share a subject and does not require institutions or admission records. A new integration test exercises three synthetic exams, subject discovery and an unavailable association. The targeted exam/subject, selection and API contract run passed **15 tests**. A broader suite covering catalogue, topics, syllabuses, selection, permissions, marketplace catalogue and API contract passed **58 tests** on an isolated disposable PostgreSQL database. The fixture resets its database's public schema; never use a real environment. `alembic check` against a separate disposable database reported no pending model changes, Ruff passed for the changed test, and the documentation link checker passed. No production configuration, live deployment, real questions, load test or payment was exercised.

The focused Phase 1 catalogue software can support the next phase; this is not acceptance of deployed data or the complete exam product. Implement subscriptions next, preserving PDF entitlements and the existing verified payment workflow. Actual examination and subject records must be configured and checked before students can use discovery.
