# Phase 1: examination structure and question bank

**Status:** built on branch `examination-practice`, approved by the owner on 2026-12-30. Earlier parts of the phase: [removing admissions code](phase1-remove-admissions.md) and [owner control](phase1-owner-control.md).

## Examinations and subjects

`python -m app.cli seed` adds JAMB UTME (25 subjects), WAEC WASSCE (36) and NECO SSCE (36). It already runs on every deploy. It only adds what is missing, so staff changes are kept.

| Body | Source of the subject list | Confidence |
| --- | --- | --- |
| JAMB | [E-syllabus portal](https://ibass.jamb.gov.ng) | Official |
| WAEC | [WASSCE entry regulations](https://waecnigeria.org/node/102) | Official |
| NECO | [2027 timetable, reproduced by MySchoolGist](https://myschoolgist.com/news/neco-ssce-timetable/) | Third party. Not confirmed on NECO's own site |

The bodies share subjects, so topics are entered once. An examination can show its own name for a subject: JAMB shows "Use of English" where the others show "English Language". WAEC's Citizenship and Heritage Studies and Digital Technologies are left out because WAEC does not examine them until 2028.

## Question bank

| Table | Holds |
| --- | --- |
| `exam_papers` | Real papers: examination, subject, year, sitting |
| `question_sources` | Where questions came from, the licence, the credit line and any permission |
| `questions` | Placement (examination, subject, topic, subtopic), origin and publication state |
| `question_versions` | Wording, options, answer, explanation, difficulty. Never edited or deleted |
| `question_validations` | Answer checks. Never edited or deleted |

### How a question gets published

1. Staff record a source. Someone else approves it.
2. Staff add the question as a draft.
3. Someone else answers it, and confirms that only one option is right and that the explanation is correct. The server compares their answer with the stored one and decides whether it passed.
4. A reviewer publishes the newest version, if its latest check passed and its source is approved and in date.

Editing creates a new version. The old version stays published until the new one is checked and published. The super admin can do every step alone, but still has to answer the question. Their self-checks are marked.

### Rules the database enforces

- A published question must point to a passed check of the version being shown.
- A past question must have a paper and question number, and cannot be created with AI.
- Options must be different, and the correct option must exist.
- Versions and checks are append-only.
- A practice question cannot be published twice for the same examination and subject. Real papers may repeat questions.

### Rules the service enforces

- Accepted licences: public domain, CC0, CC BY and CC BY-SA (3.0 and 4.0), filed written permission, and PrepZentra's own work. Non-commercial and no-derivatives licences are refused, because the service is paid.
- Original work cannot be recorded as a past question.
- Withdrawing a source takes all its questions down in the same transaction.

## Access

| Permission | Roles |
| --- | --- |
| `questions.read`, `questions.write` | Editor, publisher, super admin |
| `questions.review` (approve sources, check, publish, withdraw) | Publisher, super admin |

Only staff routes exist, under `/admin/question-bank`. They show correct answers, so candidates get separate routes in phase 4.

## Known limits

- There are no topics or questions yet. Topics come with the syllabus work in phase 3.
- Questions are text only. Diagrams and images are not supported.
- When a dated permission expires, publishing is blocked, but questions already published stay up. Phase 4 must check the date before showing a question.
- A failed check on a published version does not take it down. A reviewer must withdraw it.
- There is no staff screen for the question bank; it is API only until phase 6.

## Tests

Phase 1 tests only, as the owner decided: `test_question_bank.py`, `test_question_bank_concurrency.py`, the academic, plan, role and sign-in tests, the permission matrix and the API contract. The full suite has not been run on this code.
