# Sprint 0: Discovery and approval

Status: approved by the project owner in conversation; Sprint 1 authorized. Source: Agile Implementation Plan v2.1, 8 December 2026. This is a backend-first plan, not evidence that stakeholder decisions have been made.

## Goal and scope

Confirm the release scope, trust boundaries, repository plan and unresolved policies before development. Release one supports accounts, a catalogue of licensed PDFs, job information, payment-confirmed downloads and administration. Native mobile apps, social features, messaging, a video LMS and customer-facing AI are outside release one.

The backend is one FastAPI modular monolith with separately deployable API and worker processes, PostgreSQL, Redis and private S3-compatible storage. See [ADR 0001](../adr/0001-backend-boundaries.md). Backend delivery precedes frontend integration.

## Backlog and traceability

| Item | Sprint | Backend outcome and acceptance focus |
| --- | --- | --- |
| S0-01, S0-03, S0-05 | 0 | Scope, prioritized backlog, threat model and architecture/repository decisions are reviewed. |
| S0-02, S0-04 | 0 | Owner approves design, costs, hosting, policies, content rights and payment onboarding; these need stakeholder evidence. |
| S1-01–02 | 1 | Local services, CI, database foundation and a fresh migration work. |
| S1-03–05 | 1 | Registration, verification, sessions, recovery, CSRF, privileged MFA, RBAC, audit, rate limits and health probes; token, role and account isolation tests pass. |
| S2-01–05 | 2 | Catalogue, jobs, pages, secure file intake, publication and search; publishing and visibility restrictions are tested. |
| S3-01–10 | 3 | Cart, server pricing, payment states, Paystack verification, reconciliation, refunds, financial idempotency and guards, audit and immutable receipts; financial acceptance tests pass. |
| S4-01–06 | 4 | Entitlements, quota, one-use grants, private downloads, watermarking, outbox and notifications; concurrency and failure tests pass and OpenAPI is frozen. |
| S5–S6 | 5–6 | Frontend sprints; excluded from the present backend-only scope. Backend integration support remains subject to approval. |
| S7-01–05 | 7 | Backend load/security checks, recovery drills, UAT evidence and handover; production actions require the approvals specified in the plan. |

Priorities follow sprint order. Stories remain subject to capacity, acceptance criteria and owner prioritization; the source plan labels the schedule and several implementation policies as proposed.

## Review and acceptance checklist

- [ ] Owner confirms release scope and prioritized backlog.
- [ ] Stakeholders approve sitemap and desktop/mobile mockups. These are frontend deliverables and are not supplied here.
- [ ] Simon reviews the [threat model](../threat-model.md) and [architecture decision](../adr/0001-backend-boundaries.md).
- [ ] Owner approves hosting and cost, refund and download policies, licensed content and payment onboarding.
- [ ] Owner and Simon review the [risk and decision register](../risk-register.md), including financial retention, approval thresholds and receipt obligations.
- [ ] Simon records Sprint 0 acceptance and authorizes Sprint 1.

The owner approved Sprint 0 in conversation. Specific policy values, technical review evidence and design artifacts remain to be recorded; approval does not invent those details. Each subsequent sprint still requires approval before moving on.
