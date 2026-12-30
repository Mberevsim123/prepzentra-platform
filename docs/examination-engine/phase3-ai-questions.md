# Phase 3: AI question generation and checking

**Status:** built on branch `examination-practice`; approved 2026-12-30. A [real trial](phase3-trial.md) worked, but showed that a stronger checking model is needed before any subject is switched on. Backend only; staff screens come in phase 6.

## Candidates never wait

Questions are made ahead of time by a background job and stored. Practice (phase 4) reads only published questions, so it keeps working when every AI provider is down.

When a session starts, the server will pick the whole set at once and show it one question at a time.

| Exam subject | Questions per session | Bank target |
| --- | --- | --- |
| JAMB Use of English | 60 | 300 |
| Other JAMB subjects | 40 | 200 |
| WAEC and NECO English | 60 | 300 |
| Other WAEC and NECO subjects | 50 | 250 |

The JAMB numbers follow the real test. The WAEC and NECO numbers are our starting values: no official figures were found. The super admin can change any of them. The target is five sessions, so repeat sessions differ. A subject is `ready` when it has enough published questions for one full session.

## From syllabus to published question

1. **Syllabus.** A reviewer adds the official syllabus by web address (page or PDF) or by pasting its text.
2. **Topics.** The Examination Research agent lists topics, each with a quoted line. The server keeps a topic only if that line and the topic's name are really in the syllabus. The syllabus text is then deleted; topic names and an outline in our own words remain.
3. **Writing.** For the topics furthest behind, the Question Generation agent and the JAMB, WAEC or NECO agent write five original questions per job.
4. **Fixed checks.** The server refuses a question that lacks four different options, names an exam or a past question, needs a picture, contains markup or links, refers to options by letter, looks like instructions to an AI, or repeats an existing question.
5. **Independent answer.** A different AI provider answers the question. It is not shown the stored answer or explanation, and the options are in a new order.
6. **Quality review.** The second provider then checks the explanation, topic, clarity, exam standard and repeats.
7. **Decision.** The server compares the two answers. Any disagreement, doubt, missing reply or failed point leaves the question unpublished.
8. **Publishing.** Questions that pass are published at once through the same function staff use. No person reviews them first, as the owner decided.

A database trigger refuses a check made by the provider that wrote the question. AI questions can never be recorded as past questions.

## Controls

- **Off by default.** Only the super admin can switch a subject on. That also approves the source all AI questions are filed under.
- **Spending.** Question work stops at US$4 a day and counts towards the US$5 limit for all agents, which leaves room for the others. The limit is checked before each call, so calls already running can pass it slightly.
- **Stopping.** The agents kill switch, pausing any agent involved, or switching the subject off stops work before the next AI call or publication.
- **Taking questions down.** Staff can withdraw one question. Withdrawing the source "PrepZentra AI practice questions" takes them all down and stops generation.
- **Failures.** A job is tried three times. Saved drafts are kept, so a retry does not pay for writing again. A topic whose last three jobs published nothing rests for a day.
- **Many workers.** Two jobs run at once across all workers. A worker that lost its job cannot write late.
- **Agents.** Eight were added. Their only question-bank tool, `questions.coverage`, is read-only.

## Staff API

All under `/admin/question-generation`: `GET coverage`, `GET subjects/{exam}/{subject}/topics`, `PUT subjects/{exam}/{subject}` (super admin), `GET` and `POST references`, `PATCH topics/{exam}/{topic}`, `GET jobs`.

## Limits

- **Two AIs can agree on a wrong answer.** This is most likely in subjects that rest on memory, such as Literature, Government and the Nigerian languages. Checking a sample of each subject by hand is advised, and candidates will be able to report a question from phase 4.
- At least two AI providers must be working, or nothing is published.
- Scanned PDFs, and syllabuses over 60,000 characters, must be pasted as text for one subject.
- Text only: no diagrams or underlined words, which some subjects need.
- A new syllabus adds and updates topics. Staff archive topics that were dropped.
- Similar questions are found by shared words. A repeat in quite different words relies on the AI review.
- Nothing can detect every resemblance to an unlicensed paper. The writer is told not to copy, and the source can be withdrawn.

## Tests

- 38 generation tests, 34 fixed-check tests and 1 test with eight workers at once pass.
- 65 existing agent and permission tests pass, as do the question bank, gateway, web research and owner control tests.
- Migration `0047` goes up, down and up again and matches the models. The database refuses to go back while AI questions exist.
- Not run: the full suite, which waits until every phase is complete, and a trial with a stronger checking model.
