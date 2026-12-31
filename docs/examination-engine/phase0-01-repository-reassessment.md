# Phase 0, task 1: repository assessment against the candidate-practice brief

**Date:** 2026-12-30. **Assessed:** the local working tree on top of commit `9ebd7bc`. **Status:** approved by the owner on 2026-12-30. It describes the code before [task 1.1](phase1-remove-admissions.md). No code, migration or data was changed during the assessment.

This replaces the [21 December assessment](assessment.md), which was written before the academic and subscription code existed and against a brief that included institutions and admissions.

## Summary

1. **The marketplace is a sound base.** Accounts, Paystack payments, receipts, refunds, background jobs, the AI gateway and the agent controls can all be reused.
2. **Work on the examination engine has already started.** The tree holds a subject catalogue and subscription plan drafts. It has no question bank, subscription purchase, practice engine or candidate screens.
3. **About half of the academic code is out of scope.** It models universities, faculties, programmes and admission rules, which the new brief excludes. It can be removed cheaply now, because it has not been committed and is not in the development database.
4. **None of the examination work is in Git.** It exists only on this computer.
5. **Content is the largest risk.** No authentic past questions have been obtained, authenticated or licensed. Code cannot solve this.

## What exists for each part of the brief

| Brief | State | Evidence and gap |
| --- | --- | --- |
| Body → subject → topic → subtopic | Built, no data | [Academic models](../../backend/app/modules/academic/models.py). There is an extra `Examination` level between body and subject. Keep it: it separates, for example, WAEC school and private candidates. The interface can hide it when a body has one examination. |
| Examination years | Missing | No year or sitting is modelled. |
| Syllabus versions | Built, no data | Versioned, reviewed and snapshotted. |
| Source and rights evidence | Partly built | Evidence can attach to a syllabus, but not to a question or paper. |
| Questions, options, answers, explanations, versions, validation | Missing | |
| Subscription plans | Staff API only | Price, duration, examination scope, approval and archive in [subscriptions](../../backend/app/modules/subscriptions/service.py). Candidates cannot see or buy a plan. |
| Subscription purchase, activation, expiry, renewal, access checks | Missing | Orders have a `sale_kind`, and subscription orders are deliberately refused at payment. |
| Practice sessions, marking, progress, bookmarks, reports | Missing | |
| Examination agents | Missing | A general "Educational" agent can only save a draft web page. It does not produce structured questions. |
| JAMB section | PDF listing only | [JAMB page](../../frontend/src/app/%28site%29/jamb/page.tsx). |
| WAEC and NECO sections | Missing | No pages or menu entries. |
| Admin screens for examinations and plans | Missing | The backend routes exist; nothing in the frontend calls them. |

## What to reuse

| Need | Existing component |
| --- | --- |
| Sign-in, roles, MFA, CSRF protection | [Dependencies](../../backend/app/core/dependencies.py), [permissions](../../backend/app/modules/identity/permissions.py) |
| Payment verification, idempotency, reconciliation | [Payment service](../../backend/app/modules/payments/service.py). The server re-verifies with Paystack, locks order then payment, and allows one accepted payment per order. |
| Receipts | [Receipt service](../../backend/app/modules/receipts/service.py). Lines use a title and price snapshot, so a plan line fits. |
| Notifications and reliable events | [Outbox](../../backend/app/events/outbox.py) |
| AI providers with fallback | [Gateway](../../backend/app/integrations/ai/gateway.py): Anthropic, OpenAI, Gemini, Groq |
| Agent permissions, approvals, budgets, kill switch | [Policy](../../backend/app/modules/agents/policy.py), [orchestrator](../../backend/app/modules/agents/orchestrator.py) |
| Web research | [Safe fetch](../../backend/app/integrations/web/fetch.py) |
| Interface components and API client | [Components](../../frontend/src/components), [client](../../frontend/src/lib/api/client.ts) |

## Findings

### 1. Out-of-scope admissions code (high; decision needed)

| Measure | Admissions only | Total |
| --- | --- | --- |
| Academic tables | 11 | 26 |
| Academic admin routes | 41 | 80 |
| Migrations `0019`–`0043` | 12 | 25 |
| Lines in models, service, repository and schemas (approximate) | 1,830 | 3,340 |

The tables cover institutions, units, programmes, offerings, admission requirements, rule sets and subject combinations.

They are nearly self-contained. Nothing in the subject catalogue or subscription module depends on them. The only link to retained code is two optional columns on `academic_evidence`.

**Recommendation: remove them before the first commit.** The development database is at `0016` and the last commit ends at `0018`, so neither contains these tables. Removal is therefore an edit to unapplied migrations, not a data migration. Once deployed, it would need a destructive migration. Production was not inspected; check its migration version first.

### 2. Uncommitted work (high)

Git reports 73 changed or untracked paths, including all of the academic and subscription code. A disk failure would lose it, and CI has never run on it.

The default `git` command also fails on this Mac because the Xcode path is broken. Homebrew's Git at `/usr/local/opt/git/bin/git` works.

### 3. Content rights and authenticity (high; blocks past questions)

The [rights register](rights-register.md) records no permission for any JAMB, WAEC or NECO paper. The [research record](research-coverage.md) lists every year from 2017 to 2026 as "not verified" for all three bodies.

The past-question feature can be built, but it must launch empty until papers are licensed. Original practice questions do not depend on that, so they are the realistic first content.

### 4. Subscriptions cannot pass through the current payment path (high; phase 2)

- `order_items.product_id` is mandatory, so an order line cannot hold a plan.
- `confirm_payment` always creates PDF entitlements. It needs to choose the benefit from the order type, inside the same transaction.
- Refund completion, offline payment and manual access also assume PDFs.
- The current guard raises an error for subscription orders. The reconciliation job does not catch errors per payment, so one such order with a successful payment would stop that run for every customer. This cannot happen today because nothing creates these orders. Fix it before enabling them.

### 5. Approval rules conflict with a single owner (medium; decision needed)

Syllabus versions and subscription plans must be approved by someone other than their creator, and the database enforces this. Plan routes also require MFA, even for the exempt super admin.

If the owner works alone, no plan or syllabus can be approved. This differs from the owner's decision that the super admin publishes products in one step.

### 6. AI generation needs its own pipeline (medium; phase 3)

- The gateway returns free text or tool calls. It has no structured question format, so output needs strict validation.
- The daily AI limit (default $5) is shared by all agents. Bulk generation could use it up and stop the customer assistant.
- Agent jobs run in the same single worker process as payment reconciliation and email. Generation needs its own concurrency limit.
- Independent answer checking should use a different provider from the generator. On 10 December only Gemini and Groq had credit; this was not rechecked.

### 7. Protection of paid questions (medium; phases 4 and 5)

- Rate limiting stops working if Redis is down, because it fails open. Paid question delivery needs a limit held in PostgreSQL as well.
- Redis holds rate limits and short-lived agent and sign-in state. There is no general caching layer.

### 8. Misleading JAMB page (medium)

The page advertises "CBT-style timed practice" and "All core UTME subjects". It only lists PDFs, and no interactive practice exists. Correct the wording now or accept the risk until phase 6.

### 9. Smaller gaps

- **Frontend tests:** none exist. CI only checks types and builds. The practice interface needs automated tests.
- **Privacy:** many candidates will be under 18, and accounts record no age or guardian consent. This needs legal advice. Practice history must also be added to data export and erasure.
- **Categories:** WAEC and NECO products share a "JAMB & WAEC" category. Each needs its own before its page can list PDFs.

## Architecture direction

Keep the modular monolith and add two modules.

- **`academic`** (existing, reduced): bodies, examinations, subjects, topics, syllabuses.
- **`questions`** (new): papers and years, questions, immutable versions, options, answers, sources, validation, publication.
- **`subscriptions`** (existing, extended): plans, subscription periods, access checks.
- **`practice`** (new): sessions, answers, marking, progress, bookmarks, reports.

Rules to hold throughout:

- Practice reads only published questions from PostgreSQL, so it keeps working when AI providers are down.
- A question is either `PAST` or `ORIGINAL`. The database refuses a `PAST` question without a source and rights record.
- The question response never contains the answer. The server marks each submission once.
- PDF entitlements and examination subscriptions stay in separate tables, and neither grants the other.
- Agents may draft and check questions. They cannot publish them, change payments or activate subscriptions.

## Proposed next tasks

Each task stops for approval.

| Order | Task | Done when |
| --- | --- | --- |
| 1.1 | Remove the admissions code | Catalogue and plans still work; migrations run up, down and up; full test suite passes |
| 1.2 | Configure JAMB, WAEC and NECO with their subjects | Repeatable setup command; each subject list has an official source |
| 1.3 | Papers and years | A paper records body, year, sitting and subject |
| 1.4 | Questions, versions, options, answers and explanations | Exactly four options and one correct answer, enforced by the database |
| 1.5 | Sources, rights and validation records | An unlicensed past question or unverified answer cannot be published |
| 2.x | Subscription purchase through to refunds | Finding 4 closed, with concurrency tests |

The existing [backlog](backlog.md) should be rewritten to this order once approved.

## Checks run

| Check | Result |
| --- | --- |
| Backend tests | 541 passed, none failed: 531 unit, integration, security and contract tests, then 10 concurrency and performance tests run alone |
| Backend line coverage | 90% (the CI minimum is 80%) |
| Backend lint (Ruff) | Passed |
| Migrations up, down to empty, and up again | Passed, latest `0043` |
| Models match migrations | Passed |
| Frontend type check | Passed |
| Documentation links | Passed |

The frontend production build, dependency scans, container builds and end-to-end payment script were not run.

## Limits of this assessment

Production, live Paystack, AI provider accounts and real traffic were not inspected. Row counts come from a read-only query of the local development database. Tests ran on a temporary PostgreSQL 15 server; CI and Docker use version 16. Content rights and privacy points need qualified legal advice.
