# Monitoring, Alerting and Logging (plan §17)

## Signals
* **Logs:** JSON to stdout — `timestamp, severity, service, module, correlation_id, message` + event fields.
  Secrets, tokens, passwords, card-like numbers and `Authorization` values are redacted.
* **Errors:** Sentry when `MONITORING_DSN` is set (PII disabled, request data scrubbed).
* **Traces:** OpenTelemetry FastAPI instrumentation when `OTEL_ENABLED=true` (export via standard OTEL env vars).
* **Health:** `/health/live` (process) and `/health/ready` (DB + Redis) for orchestrator probes.
* **Business/ops state:** `GET /api/v1/admin/operations/summary` (outbox), `/admin/reports`, `/admin/reconciliation`.

## Alerts (initial thresholds — tune after launch)
| Alert | Source | Threshold |
|---|---|---|
| API availability | `/health/ready` | 2 consecutive failures |
| 5xx rate | access log `http_request` status ≥ 500 | > 1% over 5 min |
| p95 latency | `duration_ms` | > 800 ms over 10 min |
| Overload | `database_unavailable` in logs | any (add workers or connections) |
| Redis | `rate_limit_backend_unavailable` or `practice_cache_unavailable` in logs | any (rate limits are off meanwhile) |
| Outbox backlog | `outbox.PENDING` | > 500 or oldest > 10 min |
| Failed events | `outbox.FAILED` | > 0 |
| Payment failures | `payments` FAILED ratio | > 20% over 30 min |
| Reconciliation | open cases | > 0 (email to finance on creation) |
| Receipt generation | receipts PENDING > 15 min | > 0 |
| Email delivery | notifications FAILED/BOUNCED | > 5% daily |
| Storage | `StorageError` in logs | any |
| Security: auth | `identity.login` FAILURE audit events | > 50/min or > 10/min per account |
| Security: webhooks | `payments.webhook_rejected` | > 5/min |
| Security: idempotency | `IDEMPOTENCY_KEY_REUSED` responses | spike vs baseline |
| Security: refunds | `refunds.requested` per officer | > 10/day |
| Security: privileges | `identity.role_assigned` | any (notify Simon) |
| Security: uploads | `catalogue.file_rejected` | any |
| Downloads | `download_events` DENIED per user | > 20/hour |

Useful SQL:
```sql
SELECT status, count(*), min(created_at) FROM outbox_events GROUP BY status;
SELECT kind, count(*) FROM reconciliation_cases WHERE status='OPEN' GROUP BY kind;
SELECT action, outcome, count(*) FROM audit_events WHERE timestamp > now() - interval '1 hour' GROUP BY 1,2 ORDER BY 3 DESC;
```
