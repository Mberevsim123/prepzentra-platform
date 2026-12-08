# Incident Response (plan §18.3)

Severity: **SEV1** data breach, payment integrity failure, full outage · **SEV2** partial outage, failing webhooks,
security control degraded · **SEV3** minor.

1. **Detection** — Sentry alerts, monitoring alerts (monitoring.md), security signals (failed-login spikes, invalid
   webhook signatures, idempotency conflicts, refund anomalies, rejected uploads), customer reports.
2. **Investigation** — use `correlation_id` (`X-Request-ID`) to join API logs, outbox events and `audit_events`
   (`GET /api/v1/admin/audit`). Download abuse: `GET /api/v1/admin/downloads/events`.
3. **Containment** — WAF block rules; suspend accounts (`POST /admin/users/{id}/status`), revoke sessions
   (`POST /admin/users/{id}/sessions/revoke`); revoke entitlements; set `PAYMENT_PROVIDER` traffic off by blocking
   checkout at the WAF if payment integrity is in doubt; rotate exposed secrets (secrets.md).
4. **Eradication** — patch, redeploy via the normal pipeline (expedited review by Simon).
5. **Recovery** — restore if needed (backup-restore.md), run reconciliation, drain outbox, verify.
6. **Evidence preservation** — export relevant `audit_events` (append-only) and logs before retention expiry;
   snapshot the database; record timeline.
7. **Required notifications** — NDPA: notify the Nigeria Data Protection Commission within 72 hours of becoming aware
   of a personal-data breach where required, and affected users without undue delay if high risk (confirm with legal);
   notify Paystack for payment-related incidents.
8. **Post-incident review** — blameless review within 5 working days; update the threat model and tests.
