# Task 1.1: remove institution, programme and admission code

**Status:** done on branch `examination-practice`, approved by the owner on 2026-12-30.

## Problem and solution

About half of the academic module modelled universities and admission rules, which the brief excludes. None of it had been released, so it was deleted from the code and from the unreleased migrations. The full earlier version is in commit `4321322`.

## What changed

- **Tables:** 11 removed; 15 academic tables remain.
- **Admin routes:** 41 removed; 39 academic admin routes remain. The public catalogue routes are unchanged.
- **Migrations:** 12 deleted (`0024`-`0030`, `0033`, `0036`-`0039`). `0031`, `0034` and `0040` now follow the nearest remaining migration. Numbers were kept, so gaps are expected.
- **Evidence:** a source and rights record now always belongs to a syllabus. Task 1.6 extends this to questions.
- **Tests:** 17 admissions-only files removed. Evidence tests were moved from admission requirements to syllabuses, so their coverage of review, races and expiry is kept.
- **Documents:** API and schema references regenerated. Older solution records remain as history.

The marketplace's own institutions, used by PDF products, are separate and unchanged.

## Risk

A database that already ran the deleted migrations cannot use this version. The local development database is at `0016` and the released code ends at `0018`, so neither is affected. **Production was not inspected; check it before deploying.**

## Checks

| Check | Result |
| --- | --- |
| Backend tests | 445 passed, none failed (541 before; the difference is removed admissions tests) |
| Backend line coverage | 89% (90% before; the CI minimum is 80%) |
| Migrations up, down to empty, and up again | Passed |
| Upgrade from the released schema (`0018`) | Passed, on an empty database |
| Models match migrations | Passed |
| Backend lint and frontend type check | Passed |

After the full run, one formatting-only edit was made to the academic service. Lint and the 12 evidence tests were rerun and passed. Tests used PostgreSQL 15; CI uses 16.
