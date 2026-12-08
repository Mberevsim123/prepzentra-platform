# Backup, Restore and Disaster Recovery (plan §18)

## Strategy
* **Primary:** managed PostgreSQL with automated daily snapshots + point-in-time recovery (WAL), encrypted at rest.
* **Secondary:** `infra/backup/backup.sh` nightly logical dump (custom format), SHA-256 manifest, GPG-encrypted to the
  backup key, copied to a separate account/bucket with restricted access and object lock.
* **Object storage:** bucket versioning + replication; receipts and purchased files are reproducible from the database
  (receipt snapshots, clean source files), but versioning avoids regeneration cost.
* **Configuration/secrets:** stored in the secrets manager with version history (see secrets.md).

Proposed targets (to be approved before production — plan §18.2): **RPO ≤ 15 min** (PITR), **RTO ≤ 2 h**.

## Restoration drill (monthly, and before go-live)
```bash
SOURCE_DATABASE_URL=postgresql://…/prepzendra_prod_replica \
SCRATCH_DATABASE_URL=postgresql://…/prepzendra_restore_drill \
infra/backup/verify_restore.sh
```
Checks row counts, allocated payment totals, receipts, audit events, receipt sequence and that the immutability
triggers exist after restore. Record the result in the operations log.

## Disaster recovery procedure
1. Declare incident (incident-response.md); freeze deployments.
2. Restore database (PITR to the latest safe point or `infra/backup/restore.sh`).
3. Restore/point object storage to the replica bucket.
4. Restore configuration; **rotate** secrets if compromise is suspected.
5. Redeploy the last known-good image; run migrations to head.
6. Run `python -m app.cli reconcile` — re-applies Paystack settlements made after the restore point; review new
   reconciliation cases.
7. Run `python -m app.cli drain-outbox`; verify receipts/notifications.
8. Smoke test, then reopen traffic at the WAF.
