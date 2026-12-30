# Phase 1, solution 19: staff selection of admission requirement versions

**Status: implemented and tested; user requested continuation.**

## Problem and decision

Multiple admission requirement versions may be approved for the same offering, cycle and entry route; approval currently provides no unambiguous staff choice. [JAMB stresses current institution-specific information](https://www.jamb.gov.ng/uploads/bulletins/acda093c-80ff-4de6-b5d9-0eb7377325dd.pdf#page=6), while its [eligibility checker](https://eligibility.jamb.gov.ng/) distinguishes programmes and entry routes. [PostgreSQL partial unique indexes](https://www.postgresql.org/docs/current/indexes-partial.html) can enforce one selected row per scope without altering historical approvals.

Introduce an explicit staff-only selection on an approved requirement; require independently attested, unexpired `REFERENCE` evidence for that exact requirement and the institution country's two-letter code, and recheck the offering, institution, country, programme and optional unit when selecting. The selector must be a different user from the requirement author and have the existing evidence-review permission and verified MFA. A partial unique index permits at most one selected record for an exact offering, cycle and route. Staff must clear the old selection before selecting another; this intentional gap fails closed rather than silently replacing it. Archiving a requirement clears its selection. Preserve legacy data with no selected records and do not seed anything.

Selection is a staff assertion, not proof of academic accuracy, accreditation, source rights, current admissions rules or student eligibility. Parent state or evidence may change later; no public endpoint or recommendation is introduced. Future consumers must revalidate all relevant dependencies and evidence transactionally rather than trusting the selected flag alone. Prior approvals remain unchanged.

## Acceptance criteria

Add a backward-compatible migration with partial uniqueness and coherent status/actor/time checks. Provide staff-protected select and clear operations and expose the selection in staff-only requirement responses. Lock related rows consistently, ensure audit and changes commit together, and handle simultaneous selection without N+1 queries or unhandled uniqueness failures. Require active parent chain and exact-scope current evidence for selection, independent author/selector, dedicated permission, verified MFA and CSRF. Clearing must remain possible after evidence expires or parents are archived. Test legacy records, unique selection, clear/reselect, archive behavior, inactive parents, absent/withdrawn/expired/wrong-scope evidence, permissions/MFA/self-selection, concurrency, audit rollback, migrations, contract and regressions. Record exact results and limitations.

## Operation and safeguards

Staff with `academic.evidence.review` and a verified MFA session may call `POST /admin/academic/admission-requirements/{id}/select` or `/clear-selection`. Cookie sessions also require the existing CSRF and origin checks. Selection requires an approved requirement, an active offering and parent chain, and current independently attested evidence for the exact requirement, `REFERENCE` use and the institution's stored country code (for example `NG`). The selector must differ from the requirement author. The selection audit event records the actor, requirement and evidence ID in the same transaction; a failed audit prevents the state change. Clearing remains possible when the evidence or a parent is no longer active. Archiving a requirement also clears selection.

The database enforces at most one selected version per exact offering, cycle and entry-route string, and checks that selected rows have an approved status, independent selector and timestamp. Staff must explicitly clear an existing choice before selecting its replacement; a competing selection receives a conflict. Selection queries a bounded set of rows and locks the relevant records rather than loading relationships in a loop. Scope strings are compared exactly, so staff must use consistent cycle and route spelling.

Migration `20261222_0036` preserves existing requirements as unselected. Its downgrade removes selection metadata, so export any needed selection state first; audit records remain. Review the migration's table and index locks before applying it to a production database. No production data was changed by this task.

## Limits

Selection captures a point-in-time internal assertion. Evidence can later expire or be withdrawn, and parents can later be archived; the selected flag does not automatically clear in those cases. Consumers must revalidate the parent chain and evidence at the point of use. Source and rights statements are not independently authenticated by the system. There are no public recommendations or real admission requirements populated for either 2026/27 or 2027/28 in this task, and selection is not an eligibility determination. The country code is a stored matching convention, not proof that its value is an ISO code. Production performance has not been load tested.

## Verification

- On an isolated PostgreSQL migration database, upgraded through revision `0036`, checked model drift, downgraded to `0035`, and upgraded again. One pre-existing synthetic requirement remained unselected. No production database was used.
- The broader academic, catalogue, authorization and API contract regression suite passed: **135 tests**. The evidence ID was subsequently added to the selection audit details; the focused selection suite then passed **5 tests** against the final change.
- Ruff lint and formatting checks, generated API/schema documentation, local documentation links and `git diff --check` passed.
