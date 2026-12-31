# Examination practice backlog

The brief is candidate practice for JAMB, WAEC and NECO: past questions, interactive practice and subscriptions. Work goes one phase at a time. Each phase runs only its own tests and stops for owner approval; the full test suite runs once, when every phase is complete (owner's decision, 2026-12-30). Institutions, programmes and admissions are out of scope.

Read first: [repository assessment](phase0-01-repository-reassessment.md) and [owner decisions](adr-0002-owner-decisions.md). The [previous backlog](backlog-2026-12-24.md) is kept for history.

| Task | Outcome | Status |
| --- | --- | --- |
| 0.1 | Repository assessment | Approved 2026-12-30 |
| 1.1 | [Remove institution, programme and admission code](phase1-remove-admissions.md) | Approved 2026-12-30 |
| 1.2 | [Owner control](phase1-owner-control.md): only the super admin assigns roles, and can approve their own plans, syllabuses and evidence | Done; reported with phase 1 |
| 1.3 | JAMB, WAEC and NECO set up with sourced subject lists | Done; NECO list to be confirmed |
| 1.4 | Papers: body, year, sitting and subject | Done |
| 1.5 | Questions, immutable versions, four options, one correct answer, explanation | Done |
| 1.6 | Question sources, licences and validation records, with publication blocked without them | Done |
| | Phase 1 as a whole: [question bank record](phase1-question-bank.md) | Approved 2026-12-30 |
| 2 | [Subscriptions](phase2-subscriptions.md): checkout, verified activation, receipts, expiry, renewal, refunds | Approved 2026-12-30 |
| 3 | [AI questions](phase3-ai-questions.md): syllabus topics, generation, independent checking, automatic publishing, duplicate and coverage checks | Approved 2026-12-30 |
| 4 | [Practice engine](phase4-practice.md): the full set chosen at the start, one question at a time, marking, timed mocks, progress, bookmarks, revision, reports | Approved 2026-12-30 |
| 5 | [Performance, concurrency and security](phase5-performance-security.md) | Approved 2026-12-30 |
| 6 | [Screens](phase6-screens.md): JAMB, WAEC and NECO sections, plans, practice, progress and staff pages | Approved 2026-12-30 |
| 7 | [Final checks and release checklist](phase7-release-readiness.md) | Done, awaiting approval. Load on the real server needs a test server |
| 8 | [Test payments, phone screens, speed and hardening](phase8-hardening.md) | Done, awaiting approval |

## Before the first deployment

- Confirm that production's database is at migration `0018` or earlier. If it is later, stop: the removal needs its own migration.
- Check the NECO subject list against the timetable on neco.gov.ng.
- Add credit to Anthropic or OpenAI, replace the retired `gpt-5` model name, and repeat the [AI trial](phase3-trial.md) before switching a subject on.
- Set up the edge network and the restricted database login: [runbook](../runbooks/edge-and-access.md).
- Measure speed on the real server, see [phase 5](phase5-performance-security.md).
- Decide the refund wording for subscriptions, and create the plans.
- Get legal advice on candidates under 18.
