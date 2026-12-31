# Phase 1: internal admission-rule logic

Status: implemented and tested as an internal foundation. This is not a student eligibility or recommendation feature.

## Problem and decision

Admission requirements may contain combinations and alternatives. A binary result would incorrectly treat missing, unsupported or unreviewed information as a definite answer. `AdmissionRuleEvaluator` combines explicitly supplied leaf decisions using `SATISFIED`, `NOT_SATISFIED` and `INDETERMINATE`. An `ALL` group needs all children satisfied; an `ANY` group needs one; an `AT_LEAST` group needs its configured number. A group is indeterminate when the known results cannot determine its outcome. `MANUAL_REVIEW` always remains indeterminate. These are internal logical results, not admission decisions.

There is deliberately no production fact resolver: without an injected resolver, all leaf decisions are indeterminate. A future resolver must establish scheme semantics, input authenticity, permitted use, academic review and the correct institution, programme, route and cycle. The evaluator does not compare grades, infer equivalence, revalidate selected records or evidence, verify personal facts, persist user data, or authorize a result. It is not wired to an endpoint or recommendation flow. Arbitrary caller-supplied decisions must never be treated as verified facts.

`AT_LEAST` returns indeterminate when child groups reuse the same detected fact key. Subject-grade keys include subject and scheme; scores and sittings use their respective kind and scheme; qualifications use their code. This prevents obvious double counting, but it does not identify all overlaps or equivalences across different codes, schemes or fact types. Scheme-specific allocation and expert-approved semantics are still required before any production eligibility use. An invalid resolver return is rejected. The incoming rule is revalidated before evaluation, including the existing limits of 100 nodes, eight levels and 20 children per group. Evaluation uses no database queries; repeated fact-key walks are bounded by those limits (worst case O(nodes × depth)).

## Verification and operations

Synthetic unit tests cover three-valued group outcomes, nesting, missing resolver, manual review, overlapping subject requirements, invalid resolver output and mutation after validation. Together with academic review service tests they passed **19 tests** on the disposable PostgreSQL-backed test fixture. The selected-rule, OpenAPI contract and permission regression passed **21 tests**. Ruff passed for the changed service and unit tests. The fixture recreates its configured database's public schema; use only a disposable test database. No schema migration, API, user data or production data is involved in this evaluator. Rollback removes the evaluator and its tests; no data backfill is needed.

Phase 1 remains open: verified grade and qualification schemes, source-specific interpretation, student discovery and recommendations, career mappings, current licensed data and qualified academic review are not supplied by this foundation. See [Phase 1 completion work](phase1-completion-work.md).
