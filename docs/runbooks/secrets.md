# Secrets Management (plan §4.3, §4.6)

* Secrets are injected at runtime from the platform secrets manager; never committed, never shared with AI
  collaborators, never logged (redaction filter in `app/core/logging.py`). `.env.example` holds placeholders only.
* Staging/production refuse to start with weak or default secrets (`Settings._production_guards`); production also
  requires live Paystack keys, S3 storage, ClamAV and an email provider.

| Secret | Rotation | Impact of rotation |
|---|---|---|
| `SESSION_SECRET` | 90 days or on suspicion | All sessions and CSRF tokens invalidated (users sign in again); unexpired verification/reset links invalidated |
| `APP_SECRET_KEY` | On suspicion only | Encrypts MFA secrets and outbox one-time tokens — re-encrypt MFA secrets with a migration script before rotating |
| `PAYSTACK_SECRET_KEY` | On staff change / suspicion | Roll in Paystack dashboard, update secret, redeploy; webhook signatures use the same key |
| `EMAIL_API_KEY`, `EMAIL_WEBHOOK_SECRET` | 180 days | Update provider + secret together |
| `STORAGE_*` | 90 days (scoped IAM keys) | Use two keys for zero-downtime rotation |
| DB credentials | 90 days | Separate roles: `app` (DML only), `migrator` (DDL, used by the migrate job only), read-only `reporting` |

Least-privilege database roles (production):
```sql
CREATE ROLE prepzendra_app LOGIN PASSWORD '…';
GRANT CONNECT ON DATABASE prepzendra TO prepzendra_app;
GRANT USAGE ON SCHEMA public TO prepzendra_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO prepzendra_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO prepzendra_app;
REVOKE UPDATE, DELETE ON audit_events FROM prepzendra_app;   -- defence in depth on top of the trigger
REVOKE DELETE ON receipts, payments, refunds FROM prepzendra_app;
```
