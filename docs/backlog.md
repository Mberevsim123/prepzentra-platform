# Product Backlog (prioritised) and Sprint Record

| Sprint | Objective | Stories (✓ = delivered and tested) |
|---|---|---|
| 0 | Foundation | ✓ repo structure ✓ module boundaries ✓ ADRs ✓ API standards ✓ threat model ✓ coding standards ✓ locked dependencies |
| 1 | Infra + identity | ✓ settings ✓ DB/Alembic ✓ health ✓ structured logging + correlation ✓ register/verify/login/logout ✓ Argon2id ✓ sessions (idle/absolute/rotation/revocation) ✓ password reset ✓ RBAC + seed ✓ TOTP MFA + recovery codes + step-up ✓ CSRF/origin ✓ rate limiting ✓ CI |
| 2 | Catalogue + content | ✓ categories/institutions/employers ✓ products + pricing ✓ file upload + quarantine ✓ rights records ✓ previews ✓ jobs + scheduling + expiry ✓ pages ✓ revisions ✓ full-text search ✓ filtering/pagination ✓ sanitised HTML |
| 3 | Commerce + payments | ✓ cart ✓ discounts ✓ checkout + snapshots ✓ idempotency ✓ financial guards ✓ Paystack adapter ✓ webhooks ✓ verification ✓ reconciliation ✓ refunds (maker-checker, step-up) ✓ receipts ✓ financial audit ✓ concurrency tests |
| 4 | Fulfilment + async | ✓ entitlements ✓ grants + redemption ✓ quotas ✓ scanning + sanitising ✓ watermarking ✓ outbox + workers ✓ receipt PDFs ✓ email + delivery webhooks ✓ retries/failed events |
| 5 | Hardening | ✓ permission matrix ✓ contract tests ✓ failure injection ✓ security tests ✓ performance smoke ✓ lint/security scan |
| 6 | Readiness | ✓ Docker/Compose ✓ CI/CD ✓ backup/restore scripts ✓ runbooks ✓ acceptance report |

## Open policy decisions (must be confirmed before production — plan §34)
* Download limit per purchase (default 5) and grant lifetime (default 5 min).
* Refund auto-approval limit (default 0 → every refund needs a second approver).
* Receipt number format (default `PZ-RCT-{YYYY}-{seq:06d}`), tax/VAT treatment, seller legal details.
* Idempotency retention (default 7 days), session lifetimes, data retention periods (NDPA).
* RPO/RTO targets; infrastructure provider and cost.
