# Examination engine backlog and progress

> **2026-12-30:** a new candidate-practice brief excludes institutions and admissions and requires approval after every task. See the [repository reassessment](phase0-01-repository-reassessment.md), which is awaiting owner approval. The plan below predates it.

Execution is sequential by phase. On 2026-12-23 the user authorized building and reviewing work per phase rather than requiring a separate approval after each solution. Complete, validate and document the current phase before advancing; this does not waive unresolved evidence, legal, security or academic gates. See [Phase 1 completion work](phase1-completion-work.md).

**Scope correction:** the user clarified that the product is subject-based examination practice: choose an examination and subject, answer one four-option question at a time, and receive the correct answer and explanation after submission. Institutions, programmes and admission eligibility are not prerequisites. The table below retains completed historical work; do not expand admission functionality as part of the practice release. The current acceptance criteria and next steps are in [practice scope](practice-scope.md). Source rights and accuracy apply to question content, not to the existence of the catalogue.

| Phase | Task / outcome | Status |
| --- | --- | --- |
| 0 | 1. Repository assessment and evidence | Assessment reviewed; targeted baseline tests passed |
| 0 | 2. Authoritative research, source and rights register | Incomplete: user authorised continuing while historical coverage, permissions and specialist validation remain open |
| 0 | 3. Threat model and security/privacy controls | Threat-model document prepared; proposed mitigations, decisions, implementation and feature tests remain open |
| 0 | 4. Architecture validation and approved decisions | User approved separate entitlement/typed-sale direction; other policy decisions and compatibility proof remain open |
| 1 | 1. Countries and examination bodies | Implemented and independently regression-tested again; see [solution record](phase1-01-country-bodies.md) |
| 1 | 2. Examination classification | Implemented and tested; user approved, see [solution record](phase1-02-examinations.md) |
| 1 | 3. Subject classification | Implemented and tested; user requested continuation, see [solution record](phase1-03-subjects.md) |
| 1 | 4. Topics and subtopics | Implemented and tested; user requested continuation, see [solution record](phase1-04-topics.md) |
| 1 | Academic module repository refactor | Implemented and tested; user requested continuation, see [refactor record](academic-repository-refactor.md) |
| 1 | 5. Versioned syllabus mapping | Implemented, tested and approved; see [solution record](phase1-05-syllabus-mapping.md) |
| 1 | 6. Academic institutions | Implemented, tested and approved; see [solution record](phase1-06-institutions.md) |
| 1 | 7. Academic units and faculties | Implemented, tested and approved; see [solution record](phase1-07-academic-units.md) |
| 1 | 8. Academic programme classification | Implemented, tested and approved; see [solution record](phase1-08-programmes.md) |
| 1 | 9. Institution-specific programme offerings | Implemented, tested and approved; see [solution record](phase1-09-programme-offerings.md) |
| 1 | 10. Admission requirement versions | Implemented, tested and approved; see [solution record](phase1-10-admission-requirements.md) |
| 1 | 11. Structured subject combinations | Implemented, tested and approved; see [solution record](phase1-11-subject-combinations.md) |
| 1 | 12. Examination-specific combination links | Implemented, tested and approved; see [solution record](phase1-12-combination-examinations.md) |
| 1 | 13. Versioned syllabus subtopic mapping | Implemented, tested and approved; see [solution record](phase1-13-syllabus-subtopics.md) |
| 1 | 14. Immutable syllabus classification snapshots | Implemented, tested and approved; see [solution record](phase1-14-syllabus-snapshots.md) |
| 1 | 15. Immutable subject-combination snapshots | Implemented and tested; user requested continuation, see [solution record](phase1-15-combination-snapshots.md) |
| 1 | 16. Examination-level classification | Implemented, tested and approved; see [solution record](phase1-16-examination-level.md) |
| 1 | 17. Combination dependency inspection | Implemented, tested and approved; see [solution record](phase1-17-combination-inspection.md) |
| 1 | Review of Phase 1 through solution 17 | Reviewed; user requested closure of identified gaps, see [review record](phase1-through-17-review.md) |
| 1 | 18. Academic source and rights evidence | Implemented, tested and approved; remaining Phase 1 gaps open, see [solution record](phase1-18-academic-evidence.md) |
| 1 | 19. Staff selection of admission requirement versions | Implemented and tested; user requested continuation; see [solution record](phase1-19-requirement-selection.md) |
| 1 | 20. Current selection revalidation | Implemented and tested; user requested continuation; see [solution record](phase1-20-selection-revalidation.md) |
| 1 | 21. Examination-combination revalidation | Implemented, tested and approved; see [solution record](phase1-21-combination-revalidation.md) |
| 1 | 22. Examination-link version selection | Implemented and tested; incorporated into Phase 1 work; see [solution record](phase1-22-combination-version-selection.md) |
| 1 | Selected examination-link scope validation | Implemented and targeted-regression-tested; see [completion work](phase1-completion-work.md) |
| 1 | Stateless examination subject-selection validation | Implemented and targeted-regression-tested; see [completion work](phase1-completion-work.md) |
| 1 | Staff-only structured admission-rule records | Implemented and targeted-regression-tested; see [completion work](phase1-completion-work.md) |
| 1 | Exam and subject catalogue for practice, including verification and documented configuration | Focused foundation implemented and regression-tested; see [practice scope](practice-scope.md). Real configuration and release checks remain outstanding. |
| 2 | Prepaid subscriptions, commerce, verified activation, receipts and refunds, decomposed into individual solutions | In progress: [plans](phase2-02-plan-review.md), [plan scope](phase2-04-plan-scope.md) and [sale-type guards](phase2-03-order-sale-kind.md); subscription checkout and entitlements are not implemented |
| 3 | Examination agents, authorised knowledge, generation and validation, decomposed into individual solutions | Not started |
| 4 | Practice sessions, question selection, scoring and analytics, decomposed into individual solutions | Not started |
| 5 | Worker reliability, concurrency, security hardening and backend acceptance | Not started |
| 6 | Shared responsive examination UI and navigation after backend acceptance | Not started |
| 7 | End-to-end, performance, regression, operational and deployment readiness | Not started |

See the [current audit across phases 0–7](phase0-7-status-audit.md), [audit against the original prompt through solution 19](phase1-through-19-prompt-audit.md), [review through solution 7](phase1-through-07-review.md), [earlier progress review](progress-review.md), [earlier task review](phase0-review.md) and [architecture validation](architecture-validation.md) for results and completion limits. The user approved the separate entitlement and typed-sale direction and requested continuation. Other policy decisions and research, licensing, legal and security gates remain open. Do not import examination questions, publish academic claims or release functionality until the relevant gates are resolved.
