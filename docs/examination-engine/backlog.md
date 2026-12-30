# Examination practice backlog

The brief is candidate practice for JAMB, WAEC and NECO: past questions, interactive practice and subscriptions. Work goes one task at a time, and each task stops for owner approval. Institutions, programmes and admissions are out of scope.

Read first: [repository assessment](phase0-01-repository-reassessment.md) and [owner decisions](adr-0002-owner-decisions.md). The [previous backlog](backlog-2026-12-24.md) is kept for history.

| Task | Outcome | Status |
| --- | --- | --- |
| 0.1 | Repository assessment | Approved 2026-12-30 |
| 1.1 | [Remove institution, programme and admission code](phase1-remove-admissions.md) | Done, awaiting approval |
| 1.2 | Owner control: only the super admin assigns roles, and can approve their own plans and syllabuses | Next |
| 1.3 | JAMB, WAEC and NECO set up with officially sourced subject lists | Not started |
| 1.4 | Papers: body, year, sitting and subject | Not started |
| 1.5 | Questions, immutable versions, four options, one correct answer, explanation | Not started |
| 1.6 | Question sources, licences and validation records, with publication blocked without them | Not started |
| 2 | Subscription checkout, verified activation, receipts, expiry, renewal, refunds | Plans and order types exist; the rest is not started |
| 3 | AI research, generation, independent checking, duplicate and coverage checks | Not started |
| 4 | Practice engine: sessions, marking, progress, bookmarks, revision, reports | Not started |
| 5 | Performance, concurrency, security and backend acceptance | Not started |
| 6 | JAMB, WAEC and NECO sections and the practice interface; correct the JAMB page's CBT claim | Not started |
| 7 | End-to-end, regression, load and release checks | Not started |

## Before the first deployment

- Confirm that production's database is at migration `0018` or earlier. If it is later, stop: the removal needs its own migration.
- Get legal advice on candidates under 18.
