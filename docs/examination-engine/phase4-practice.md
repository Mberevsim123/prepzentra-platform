# Phase 4: practice engine

**Status:** built on branch `examination-practice`, approved 2026-12-30. Backend only; candidate screens come in phase 6. One engine serves JAMB, WAEC and NECO.

## How a session works

1. The candidate picks an examination and subject. An active subscription for that examination is required.
2. The server picks the whole set at once and saves it: the questions, their exact wording and the order of their options. Nothing is generated and no staff step is involved.
3. The candidate reads and answers one question at a time, in any order, and can leave and come back.
4. The server marks every answer.

| | Learning | Mock examination |
| --- | --- | --- |
| Length | Up to one full session | Exactly one full session, or a whole past paper |
| Right answer and explanation | Straight after each answer | Only when the mock ends |
| Changing an answer | No | Yes, until the end |
| Time limit | None | Set per subject, kept by the server: 40 seconds per question for JAMB, 60 for WAEC and NECO |
| Ends | After the last answer, or when the candidate finishes | When the candidate finishes, or when time is up |

A candidate has one unfinished session per subject and must continue or finish it before starting another.

## Choosing questions

- Questions the candidate has not seen come first, spread evenly over the topics.
- Learning sessions can be limited to chosen topics, one difficulty, bookmarked questions, or questions last answered wrongly.
- A past paper is taken whole, in its printed order, with its year and credit line.
- Practice questions have their options shuffled for each session.
- Each question says whether it is a past or practice question, and whether AI wrote it.

## Rules the server enforces

- Every request for question content checks the subscription again. Scores and progress stay visible after it ends.
- A question is sent without its answer or explanation until they may be shown.
- In learning, the first answer counts. Sending the same answer again returns the same result.
- Someone else's session looks the same as one that does not exist.
- A question withdrawn during a session is skipped. If it was unanswered, it is left out of the marks.
- A corrected question never changes a session that has already started.
- A candidate gets at most 600 questions in 24 hours, and requests are limited per account. This slows copying of the bank but cannot stop it entirely.

## Progress, bookmarks and reports

- Progress is shown by subject and by topic. It is worked out from the answers, so it cannot drift from them.
- Candidates can bookmark or report only questions they were given.
- Reports go to staff who hold `questions.review`, without the candidate's name. Staff then correct or withdraw the question in the question bank; reports never withdraw one automatically.

## Personal data

Practice history is included in a candidate's data export. Erasing an account deletes their sessions, answers and bookmarks. Reports are kept without the person or their words.

## API

Candidate routes are under `/practice`: `examinations`, `sessions`, `progress`, `bookmarks` and `questions/{id}/reports`. Staff use `/admin/question-reports`. Details are in the [API reference](../api/openapi.json).

Setting: `PRACTICE_DAILY_QUESTIONS` (600). Session sizes and mock times are set per subject, see [phase 3](phase3-ai-questions.md).

## Limits

- A mock covers one subject. A combined four-subject JAMB mock is not built.
- One minute per question for WAEC and NECO is our starting value, not an official time.
- Finishing early shows the answers to the remaining questions.
- Speed with many candidates at once is covered in [phase 5](phase5-performance-security.md).

## Tests

- 28 practice tests pass, and 4 tests of simultaneous starts, answers and finishes.
- 106 existing tests pass for permissions, abuse, subscriptions, data export, erasure and owner control.
- Migration `0048` goes up, down and up again and matches the models.
- Not run: the full suite, which waits until every phase is complete.
