# PrepZendra Threat Model (STRIDE)

Baseline produced in Sprint 0, updated each sprint when modules, integrations or trust boundaries change.
Verification references OWASP ASVS 4.0 L2 and the OWASP API Security Top 10 (2023).

## Trust boundaries
1. Internet → CDN/WAF → API (untrusted clients, bots).
2. Paystack / email provider → webhook endpoints (authenticated by signature only).
3. API/worker → PostgreSQL, Redis, object storage (private network, service credentials).
4. Admin staff → privileged endpoints (MFA + step-up).
5. Uploaded PDFs → file-processing worker (untrusted content, restricted worker).
6. AI provider (future) → untrusted output.

## STRIDE analysis

| Threat | Asset / entry point | Mitigation (implemented) | Test evidence |
|---|---|---|---|
| **S**poofing — credential stuffing | `/auth/login` | Argon2id, rate limit per IP+email, generic errors, MFA for staff, compromised-password list | `tests/security/test_auth_security.py` |
| Spoofing — forged Paystack webhook | `/webhooks/paystack` | HMAC-SHA512 over raw body, `hmac.compare_digest`, then server-side verify | `tests/integration/test_commerce_payments.py::test_webhook_signature_and_duplicates` |
| Spoofing — forged browser callback | redirect URL | Callback never changes state; only verified webhook/reconciliation | `test_forged_callback_does_not_confirm` |
| **T**ampering — price manipulation | cart/checkout | Server-side pricing; request schemas forbid extra fields | `test_cart_server_side_pricing` |
| Tampering — receipt/audit edits | DB | Triggers block mutation | `test_receipt_snapshot_immutable`, `test_audit_append_only` |
| Tampering — mass assignment | all mutations | Pydantic `extra="forbid"` | contract tests |
| **R**epudiation | admin/finance actions | `audit_events` with actor, correlation id; maker-checker | `test_refund_maker_checker_and_completion` |
| **I**nformation disclosure — IDOR/BOLA | orders, payments, receipts, entitlements | Ownership check in policies; 404 for foreign resources | `test_cross_account_access_rejected` |
| Information disclosure — logs | logging | Redaction filter (passwords, tokens, secrets, card data) | `test_log_redaction` |
| Information disclosure — errors | exception handlers | Generic 500 body with correlation id only | `test_internal_errors_hidden` |
| **D**oS | all | WAF, request size limit, Redis rate limits, pagination caps, worker timeouts | `test_rate_limit_login`, `test_body_too_large`, `test_webhook_oversize_rejected` |
| **E**levation — admin endpoints | `/admin/*` | Deny by default, granular permissions, MFA, step-up for finance/roles | `tests/security/test_permission_matrix.py` |
| Elevation — admin ≠ finance | refunds/reconciliation | Administrator role has no financial permissions by default | `test_administrator_has_no_financial_authority` |
| Race conditions | checkout, payment, refund, quota | Unique constraints, partial unique indexes, row locks, conditional updates | `tests/concurrency/*` |
| Replay | financial mutations, webhooks | Idempotency keys, webhook dedupe, single-use grants | concurrency + integration tests |
| Malicious upload | `/admin/files/uploads` | Size/type/magic checks, quarantine, scan (ClamAV), sanitise (strip JS/OpenAction/Launch/EmbeddedFiles) | `test_file_pipeline_rejects_malware`, `test_file_pipeline_sanitises_active_content` |
| SSRF | integrations | Fixed provider base URLs; no user-supplied URLs fetched | code review |
| Supply chain | dependencies | Locked versions, pip-audit, Trivy, gitleaks in CI | `.github/workflows/ci.yml` |
| AI prompt injection (future) | ai module | Feature flag off by default, no DB/financial authority, output treated as untrusted text | `test_ai_disabled_by_default` |

## Residual risks
* Watermarking deters but cannot prevent redistribution.
* Local idempotency cannot guarantee exactly-once across Paystack; duplicate settlements are detected and
  escalated as reconciliation cases.
* Legal/NDPA obligations, retention periods and tax treatment to be confirmed before production.
