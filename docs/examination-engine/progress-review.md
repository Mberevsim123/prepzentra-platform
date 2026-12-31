# Examination engine progress review

Review date: 2026-12-21. This is a historical snapshot of the working tree at review time, not production acceptance or a claim that the complete engine exists. The schema-generator gap identified below was subsequently repaired; see [solution 4](phase1-04-topics.md), the [review through solution 7](phase1-through-07-review.md) and the [current backlog](backlog.md). The status and next-work statements below reflect only the historical review date.

## Verified state against the roadmap

| Phase or requirement | Current evidence | Remaining work |
| --- | --- | --- |
| Phase 0: assessment | [Assessment](assessment.md) documents the existing marketplace, identity, financial and agent systems; selected baseline tests were previously run. | It is not a full production audit. |
| Phase 0: research and rights | [Coverage](research-coverage.md) and [rights register](rights-register.md) cover the requested areas with sources and limitations. | Complete and authenticate the five-to-ten-year objective-paper inventory, obtain applicable rights and specialist review, verify launch syllabuses/admission data, and resolve other documented evidence gaps. User permitted incremental continuation without treating these gaps as closed. |
| Phase 0: threat model and architecture | [Threat model](threat-model.md), [architecture review](architecture-validation.md) and [ADR](adr-0001-boundaries.md) exist. The user approved the separate-entitlement and typed-sale direction. | Security/privacy controls for future components, detailed financial design and policy, and release validation remain open. |
| Phase 1: countries and examination bodies | Models, management and discovery routes, tests and migration `0019` exist; see [solution 1](phase1-01-country-bodies.md). | No initial countries or bodies are seeded; staff must verify and configure them. |
| Phase 1: examinations | Models, management and discovery routes, tests and migration `0020` exist; user approved this solution; see [solution 2](phase1-02-examinations.md). | No examination entries are seeded. |
| Phase 1: subjects | Models, exam/subject associations, routes, tests and migration `0021` exist; see [solution 3](phase1-03-subjects.md). | Awaiting user review and approval; no subjects are seeded. |
| Phase 1: remaining academic catalogue | Existing marketplace institutions were assessed, but the required academic catalogue is not complete. | Topics, subtopics, versioned syllabuses, academic institutions/faculties/programmes, admission requirements and subject combinations still need separate design, implementation and validation. |
| Phase 2: subscription and financial integration | Existing marketplace payment and fulfilment systems were assessed. | Exam subscription products, verified activation, entitlement isolation, renewal, expiration and refund policies have not been implemented as part of this initiative. |
| Phases 3–7: question bank, agents, practice, reliability, frontend and release | These remain roadmap items. Existing general-purpose agent and marketplace capabilities do not establish that examination-specific requirements are complete. | Implement and test each phase in order, including rights-aware content, expert validation, security, concurrency, user interfaces, accessibility, performance and deployment readiness. |

## Review verification

On 2026-12-21, using an explicitly selected disposable PostgreSQL database, the combined command below passed **42 tests**. Its test fixture drops the database's public schema: never target development, staging or production databases.

```sh
TEST_DATABASE_URL='postgresql+psycopg://pztest@127.0.0.1:55441/postgres' .venv/bin/pytest -o addopts='' -q \
  tests/integration/test_academic_subjects.py tests/integration/test_academic_examinations.py \
  tests/integration/test_academic_catalogue.py tests/contract/test_openapi_contract.py \
  tests/security/test_permission_matrix.py tests/integration/test_catalogue_content.py
```

Run from `backend/`. The ORM/migration consistency check passed against a separate disposable migration database, Ruff passed for the academic code and migrations, and `python3 docs/examination-engine/check_docs.py` validated local links and whitespace. These are targeted tests; they do not establish full-suite, load, production configuration, or future-subscription security coverage. The individual solution records describe earlier migration upgrade/downgrade checks; rollback was not repeated in this review.

`backend/scripts/generate_docs.py` still fails because its ownership map omits academic tables and several pre-existing tables. OpenAPI and solution-specific documentation exist, but generated schema documentation is not current. Fix and validate this documentation gap before treating schema documentation as complete. Staff MFA follows the existing policy, including its configurable super-admin exemption. Country codes are checked for format, not ISO assignment. No production migration, verified catalogue data or deployment was tested.

The academic implementation, migrations, tests and these documents are uncommitted in the current working tree; they have not been pushed or deployed as part of this work. Earlier approvals do not prove a deployment.

## Next work

Close the generated schema-documentation gap as part of validating the existing work. Obtain review/approval of the subject-classification solution. Then scope, research and implement **topics and subtopics** as one Phase 1 increment, with explicit subject relationships, lifecycle and visibility rules, access controls, safe migration, automated tests and documentation. Do not claim those topics represent a verified syllabus or import protected content without the relevant provenance and rights. Proceed to subsequent solutions only after review, and do not treat the unresolved research and release gates as complete.
