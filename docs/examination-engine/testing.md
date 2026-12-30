# Examination engine validation record

## Phase 0 task 1

This task changes documentation only. Evidence: inspected repository paths referenced by [assessment.md](assessment.md), reviewed the router registry and domain models/services, and searched `backend/app` and `frontend/src` for subscription, question-bank, practice-session and mastery concepts. The search is a discovery aid and cannot prove an absence outside those paths.

Check documentation links and whitespace with the commands recorded in the implementation report. No application, integration, security, performance, provider or live-environment tests are claimed for this task. No runtime or schema change was made.

**Test database warning:** `backend/tests/conftest.py` drops and recreates the test database's public schema. Run integration tests only with an explicitly isolated disposable database, never the application database.

## Phase 0 task 2

Research and rights inventory only: sources and limitations are recorded in [research.md](research.md) and [rights-register.md](rights-register.md). A Python `pathlib`, `re` and `urllib.parse.unquote` check of local Markdown targets and trailing whitespace passed for all six documents on 2026-12-21. It does not validate remote links. The WAEC entry page and the research paper were directly opened; the iBASS landing page required JavaScript and the NECO page had no readable lines in the direct viewer, as noted in the research. Other findings were reviewed through source search excerpts and should be rechecked before implementation. No app tests, live payment transactions, legal opinion, content licence, historic objective-question authentication or academic validation are claimed. A reachable official page is not proof of distribution rights.

Expansion: [research-coverage.md](research-coverage.md) maps every requested area to initial evidence and outstanding verification. The FUT Minna and Federal University Lokoja admissions pages were opened directly; the NECO 2025 external timetable had no readable content in the direct viewer and the WAEC Store Keeping index could not be opened directly, so findings from those sources remain provisional search excerpts. Further application or academic tests have not been performed. Task 2 remains in progress.

Follow-up research: `curl` retrieved NECO's public 2024 updated external timetable as `application/pdf` (HTTP 200); `backend/.venv/bin/python` with `pypdf.PdfReader` extracted two pages and verified that both contain the strings `2024`, `objective` and `essay`. A direct request to the purported 2025 PDF returned HTML, not a PDF; do not treat the indexed text as direct verification. These checks do not validate questions, rights, or examination dates.

The same direct check retrieved the NECO 2026 internal timetable as a two-page PDF and found `2026`, `internal`, `objective` and `essay` in the extracted document text. The 2023 internal timetable URL returned HTML rather than a PDF. These checks validate only the text stated; neither timetable supplies a question bank or licensing evidence.

## Phase 0 task 3

Documentation-only threat model: [threat-model.md](threat-model.md) records proposed controls and test scenarios, with existing code paths and known exceptions identified separately. A Python `pathlib`, `re` and `urllib.parse.unquote` check passed for local Markdown targets and trailing whitespace in all eight examination-engine documents. No new security, concurrency, financial, privacy or application tests have been executed for the unimplemented examination engine. The planned acceptance scenarios must not be represented as passing tests.

## Future acceptance work

Each later task must define and execute its own tests before being marked complete. Anticipated suites include existing financial and identity regression tests, subscription lifecycle and concurrent activation tests, API contracts, access-control and answer-secrecy tests, worker fault injection, source and academic evaluations, and frontend accessibility/end-to-end tests. These are planned, not executed or passed.

## Review of tasks 1–3

The review ran 20 existing baseline tests successfully against an isolated disposable PostgreSQL instance and documented their exact command and limits in [phase0-review.md](phase0-review.md). This is not evidence of implemented examination functionality. Run `python3 docs/examination-engine/check_docs.py` from the repository root to repeat the local link and whitespace checks; this does not verify external sources or factual correctness.

## Phase 0 task 4

On 2026-12-21, the existing financial concurrency suite passed **8 tests in 67.11 seconds** against the disposable `127.0.0.1:55441` PostgreSQL cluster and fake integrations. From `backend/`, the command was:

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q tests/concurrency/test_financial_concurrency.py
```

The suite includes concurrent checkout, payment initiation/confirmation, first-file publication, refunds and discounts for existing marketplace products. It does **not** test subscriptions, mixed carts, new migrations or production Paystack. The test fixture drops the configured database's public schema; rerun only with a newly provisioned disposable database. The temporary cluster was stopped. Proposed new architecture tests are explicitly marked planned in [architecture-validation.md](architecture-validation.md).
