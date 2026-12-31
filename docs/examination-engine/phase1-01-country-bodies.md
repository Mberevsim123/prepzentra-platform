# Phase 1, solution 1: countries and examination bodies

**Status: implemented and reviewed.** This is one incremental solution, not the complete academic catalogue or practice engine. The user approved the architectural direction on 2026-12-21; other policy and research gaps remain open.

## Problem and research

The existing marketplace categories and institutions do not identify examination authorities independently of products. The academic catalogue needs durable, administratively managed countries and examination bodies before later exam, subject and syllabus work. ISO describes [alpha-2 country codes](https://www.iso.org/iso-3166-country-codes.html) as general-purpose identifiers, while [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) support database-enforced referential integrity. The API will validate the **shape** of a country code; it will not claim that every syntactically valid code is officially assigned. Staff must verify entries against authoritative sources.

## Decision and acceptance criteria

- Add isolated country, examination-body and country/body association tables, with UUIDs, uniqueness, database constraints and no destructive changes to existing data. A many-to-many relationship allows one authority to operate across countries.
- Authorized staff with the existing `catalogue.manage` permission can create and update records and their country associations. Requests reject unknown fields, duplicates are handled safely, operations are audited, and existing authentication, staff MFA/exemption, CSRF and permission rules apply. An unprivileged customer or anonymous caller cannot change records.
- Public read APIs return only active countries and bodies, use bounded pagination and may filter bodies by country. Archiving hides affected entries from public discovery and does not delete history. No historic questions, syllabuses, admission combinations or unsupported claims are seeded.
- Backward-compatible migration `0019` must upgrade an existing database, and its downgrade must remove only the new tables. Do not downgrade a populated production database without a data-preserving rollback plan.
- Test API validation, creation, updates, duplicates, links, filtering, access denial, audit records, pagination, migration upgrade/downgrade and existing security/contract regression. Test results and limitations must be recorded before this solution is marked complete.

## Risks and boundaries

Academic data entered by staff remains unverified by the system; code shape is not country-code provenance. No legal opinion or content licence is implied. The super-admin MFA exemption remains existing policy and is not changed by this task. Exam-specific items, subscriptions, subject combinations, practice and UI are deliberately outside this solution. Research/rights gates and proposed architecture decisions remain open.

## API and operations

All paths below are prefixed with `/api/v1`. Public `GET /academic/countries` lists active countries. `GET /academic/examination-bodies` lists active bodies with at least one active country association to an active country; optional `country=NG` filters by a two-letter uppercase country code. Both accept `page` (1–10000) and `page_size` (1–100, default 20), and return `items`, `page`, `page_size`, and `total`.

Staff with `catalogue.manage` can use `GET` and `POST /admin/academic/countries`, `PATCH /admin/academic/countries/{country_id}`, `GET` and `POST /admin/academic/examination-bodies`, and `PATCH /admin/academic/examination-bodies/{body_id}`. Create a country with `{"code":"NG","name":"Nigeria"}` and a body with `{"code":"WAEC","name":"West African Examinations Council"}`. Codes are unique and immutable; names and `status` can be updated. Status is `ACTIVE` or `ARCHIVED`, and new records start active. Codes must be uppercase; body codes use letters, digits and internal hyphens. Invalid input returns 422, duplicate codes 409, and unknown records 404.

To associate an existing body and country, use `PUT /admin/academic/examination-bodies/{body_id}/countries/{country_id}` with `{"status":"ACTIVE"}`; use `ARCHIVED` to hide the association. Repeating the request updates the same association. `GET /admin/academic/examination-bodies/{body_id}/countries` lists associations, including archived ones. Staff lists include archived records. The APIs inherit the existing authentication, permission, staff MFA/exemption and browser CSRF protections; changes are audited. The complete request and response schemas are in the generated [OpenAPI contract](../api/openapi.json).

Migration `0019` creates three initially empty tables: `academic_countries`, `academic_examination_bodies`, and `academic_body_countries`. It does not seed countries or examination bodies, and does not migrate or alter marketplace categories. After deploying the migration, authorized staff must enter and link verified records before public discovery can return them. The downgrade drops all three tables and their data; export populated academic data before any rollback.

## Verification

On 2026-12-21, 36 integration, permission-matrix, OpenAPI compatibility and existing catalogue tests passed against an isolated PostgreSQL database, and all 36 passed again during the subsequent review. After the OpenAPI export and an additional archive/reactivation check, the academic integration and contract tests were rerun: 8 passed. Migration 0019 was upgraded, downgraded and upgraded again over an 0018 database containing a test user; the user remained present and the three new tables disappeared and returned as expected. Alembic's model consistency check reported no pending operations. The schema-document generator ownership gap found at the time was subsequently repaired in [solution 4](phase1-04-topics.md). No production database was changed.
