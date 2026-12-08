# Sprint 0 backend threat model

Status: draft for Simon's review. It identifies initial risks and planned controls, not implemented or verified protections.

## Assets and trust boundaries

Assets include account credentials and sessions, personal data, licensed PDFs, entitlements, orders, financial records, receipts, provider credentials and audit records. Trust boundaries are: client to API; API to PostgreSQL, Redis and private storage; API/worker to payment, email and scanning providers; external webhooks to API; administrators to privileged endpoints; and modules to each other's service interfaces.

## Threats and planned controls

| Threat | Planned control | Verification sprint |
| --- | --- | --- |
| Account takeover or cross-account access | Argon2id, hashed expiring single-use tokens, secure sessions, CSRF and ownership checks; MFA for privileged accounts. | 1 |
| Unauthorized role or admin action | Deny by default, scoped RBAC, privileged MFA and audit; test each relevant role and resource. | 1 onward |
| Malicious or unlicensed upload | Quarantine, PDF validation, isolated malware scanning and rights checks before publication. | 2 |
| Forged or replayed payment webhook | Verify raw-body signature, persist and deduplicate events, verify transaction with provider, compare reference, currency and amount. | 3 |
| Duplicate charge, refund or inconsistent settlement | Durable financial idempotency, unique constraints, locked state transitions, stable provider references and reconciliation of unknown outcomes. | 3 |
| Unauthorized or excessive downloads | Ownership and entitlement checks, atomic quota reservation, expiring hashed one-use grants and private streaming. | 4 |
| Lost or duplicated notification | Transactional outbox, deduplication, retries, dead letters and audited replay. Payment remains committed during email failure. | 4 |
| Secrets or sensitive data leakage | Managed secrets, least privilege, encryption, redacted logs and scans; no production PII or secrets in AI tools. | 1 onward |
| Service or data loss | Health checks, monitoring, backups, restore and rollback drills; verify actual recovery objectives. | 1 and 7 |

Reassess controls and add abuse cases as API contracts and deployment choices are made. Independent authorized security assessment is required before launch under the source plan.
