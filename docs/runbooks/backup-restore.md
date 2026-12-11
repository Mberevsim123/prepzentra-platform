# Backup, Restore and Disaster Recovery

## The strategy: 3-2-1, with point-in-time recovery

PrepZentra's database holds orders, payments, receipts and the audit trail. These are legal and financial records
that cannot be rebuilt from anywhere else. The plan follows the **3-2-1 rule**: three copies of the data, on two
different kinds of storage, with one copy at a different provider.

| Copy | What | Protects against | Recovery point (RPO) |
|---|---|---|---|
| 1. Live database | Railway PostgreSQL | — | — |
| 2. Same-provider backups | **Point-in-time recovery** (continuous WAL archiving, about 4 weeks) **and** Railway volume backups (daily kept 6 days, weekly kept 27 days, monthly kept 89 days) | Bad migration, accidental deletion, corruption: restore to any second | **Seconds** (PITR) |
| 3. Off-site backups | Nightly `pg_dump`, **encrypted** with the backup public key, uploaded to S3-compatible storage at a **different provider** (Cloudflare R2 or Backblaze B2), kept daily 14 days, weekly 60 days, monthly 400 days | Losing the Railway account or region, ransomware, a provider outage, and moving to another cloud | **24 hours** |

**Targets:** RPO ≤ 15 minutes for normal incidents (PITR), ≤ 24 hours if Railway itself is lost.
RTO ≤ 2 hours.

### Why not replication or snapshots alone

* **Replication (a standby database) is for staying online, not for backups.** A mistaken `DELETE` or a bad
  migration is copied to the replica within milliseconds. It is worth adding later for uptime (Railway's
  high-availability Postgres, Azure Flexible Server "zone-redundant HA" or Cloud SQL "HA"), on top of this plan.
* **Snapshots alone** can only go back to the moment they were taken (up to a day of lost payments) and live with
  the same provider as the database.
* **Point-in-time recovery plus an encrypted off-site logical dump** covers both the everyday mistakes (to the
  second) and the disasters (a separate provider). The dump is plain PostgreSQL, so the same file restores on
  Azure, Google Cloud or any PostgreSQL ≥ the version it came from. That makes it the migration path as well
  ([cloud-migration.md](cloud-migration.md)).

Uploaded PDFs and images live in object storage. Turn on **bucket versioning** there. Receipts can be regenerated
from the database; source PDFs cannot, so keep a copy of the originals or enable the provider's replication.

## Setting up copy 2 (Railway)

1. Railway → Postgres service → **Backups** → turn on the daily, weekly and monthly schedules.
2. Turn on point-in-time recovery: Postgres service → Backups → **Point-in-time recovery**, or
   `railway postgres pitr enable --service Postgres` from the CLI.
3. Before a risky manual operation, also take a manual backup there.

## Setting up the off-site copy

1. **Make a key pair** on your own computer, not on a server:
   ```bash
   gpg --quick-gen-key "PrepZentra backups <backups@your-domain>" rsa4096 encrypt 5y   # choose a strong passphrase
   gpg --armor --export backups@your-domain              > backup-public.asc     # goes on Railway
   gpg --armor --export-secret-keys backups@your-domain  > backup-private.asc    # goes in a password manager + offline
   ```
   The server only ever has the **public** key, so it can encrypt backups but nobody who breaks into it can read them.
   Without the private key and its passphrase the backups are useless, so store them in two safe places.
2. **Make a bucket** at a different provider (Cloudflare R2 or Backblaze B2). Turn on **object lock / versioning**
   and **lifecycle rules**: delete `prepzendra/production/daily/` after 14 days, `weekly/` after 60 and `monthly/`
   after 400. Create two keys:
   * a **write-only** key for the nightly job (no delete, no read), and
   * a **read-only** key for the weekly restore drill.
3. **Create the `db-backup` service** on Railway from `infra/backup/` with **Cron schedule** `0 0 * * *` and these
   variables:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (private network; the database is never exposed publicly) |
   | `BACKUP_S3_ENDPOINT` | The provider's S3 endpoint, e.g. `https://<account>.r2.cloudflarestorage.com` |
   | `BACKUP_S3_BUCKET` | The bucket name |
   | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | The **write-only** key |
   | `BACKUP_GPG_PUBLIC_KEY` | Contents of `backup-public.asc` |
   | `BACKUP_ENVIRONMENT` | `production` |
   | `BACKUP_PRUNE` | `0` (the bucket's lifecycle rules expire old copies) |
   | `BACKUP_HEARTBEAT_URL` | Optional: a healthchecks.io (or similar) URL, so you are emailed if a night is missed |

   The image's PostgreSQL client must be at least the server's major version. The default is 18; build with
   `--build-arg PG_MAJOR=<n>` if Railway's Postgres is newer.
4. Set the repository variable `RAILWAY_BACKUP_SERVICE=db-backup` so deploys keep the job up to date.
5. **Turn on the weekly restore drill:** GitHub environment `backup-drill` with the **read-only** key, the private
   key and its passphrase (deployment-railway.md §4), then `BACKUP_DRILL_ENABLED=true`.

## Proof that backups work

| Check | When | What it does |
|---|---|---|
| `ci` → **backup drill** | Every push and pull request | Builds the backup image, migrates a fresh database, takes an encrypted off-site backup into S3-compatible storage, restores it into an empty database and verifies it |
| `backup-verify` workflow | Every Monday 05:30 (Nigeria) and on demand | Downloads the **real** latest production backup, checks its checksum, refuses it if it is older than 36 hours, decrypts it, restores it into a throwaway database and checks the schema version, row counts, that there are users, and that the financial immutability triggers came back |
| Point-in-time restore rehearsal | Quarterly, and before go-live | Restore to a time 10 minutes ago into a new service; run `infra/backup/verify_restore.sh` against it; delete it |

A failed drill fails the workflow, and GitHub emails the repository owner. Treat it as an incident.

## Restoring

### Recent mistake (minutes to weeks ago): point-in-time recovery

1. Declare an incident (incident-response.md); pause deployments (set `DEPLOY_ENABLED=false`).
2. Railway → Postgres → Backups → **Restore to a point in time**. Pick a moment just before the mistake. Railway
   creates a **new** Postgres service next to the old one; the old one is untouched.
3. Check the new database: `SOURCE_DATABASE_URL=<new service> SCRATCH_DATABASE_URL=<an empty database>
   infra/backup/verify_restore.sh` backs it up, restores the copy and compares totals and triggers.
4. Point `DATABASE_URL` of `api`, `worker` and `db-backup` at the new service (reference variable) and redeploy.
5. Run `python -m app.cli reconcile` (Railway → api → Shell). This re-applies any Paystack payments taken after the
   restore point, so no customer loses a purchase. Review the reconciliation cases it opens.
6. Run `python -m app.cli drain-outbox`, smoke test, then remove the old Postgres service after a few days.

### Railway lost, or moving provider: the off-site copy

```bash
export AWS_ACCESS_KEY_ID=… AWS_SECRET_ACCESS_KEY=…            # read-only key
aws --endpoint-url "$BACKUP_S3_ENDPOINT" s3 cp "s3://$BUCKET/prepzendra/production/LATEST" -    # e.g. daily/prepzendra-20261211T000003Z.dump.gpg
aws --endpoint-url "$BACKUP_S3_ENDPOINT" s3 cp "s3://$BUCKET/prepzendra/production/daily/<file>" .
aws --endpoint-url "$BACKUP_S3_ENDPOINT" s3 cp "s3://$BUCKET/prepzendra/production/daily/<file>.sha256" .
TARGET_DATABASE_URL=postgresql://…new-database… infra/backup/restore.sh ./<file>   # checks the checksum, decrypts, pg_restore
```

Then deploy the application against the new database (deployment-railway.md, or cloud-migration.md for Azure and
Google Cloud) and do steps 5–6 above.

## Disaster recovery order

1. Declare the incident, freeze deployments.
2. Restore the database (point-in-time first; off-site copy if Railway is unavailable).
3. Restore or repoint object storage.
4. Restore configuration. **Rotate** secrets if a breach is suspected (secrets.md). Keep `FIELD_ENCRYPTION_KEYS`:
   it is needed to read phone numbers and two-factor secrets in the restored data.
5. Redeploy the last good release; migrations run to head automatically.
6. `python -m app.cli reconcile`, then `python -m app.cli drain-outbox`; check receipts and notifications.
7. Smoke test (`infra/smoke_test.sh <api> <web>`), then reopen traffic.
