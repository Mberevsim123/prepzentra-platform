# Moving from Railway to Azure or Google Cloud

For a fresh test site on one Azure server, with nothing to move, use [deployment-azure.md](deployment-azure.md).

The application is built so that it doesn't depend on Railway. Moving is a matter of re-creating the same pieces
elsewhere and restoring the database. Nothing in the code changes.

## What makes it portable

* **One container image** for the backend. Its role comes from `SERVICE_ROLE` (`api`, `worker`, `migrate`,
  `celery-worker`, `celery-beat`), and it listens on whatever `PORT` the platform gives it.
* **A standalone container** for the website (`frontend/Dockerfile`).
* **Plain PostgreSQL and Redis**, configured only through `DATABASE_URL` and `REDIS_URL`. A `postgres://` URL is
  accepted as-is.
* **S3-compatible object storage** (`STORAGE_*`). The off-site backups are ordinary `pg_dump` files.
* **Versioned images** in GitHub Container Registry when `PUBLISH_IMAGES=true`
  (`ghcr.io/<owner>/<repo>/backend:<commit>`, `…/db-backup:<commit>`).

## Equivalent services

| PrepZentra piece | Railway | Azure | Google Cloud |
|---|---|---|---|
| API (`SERVICE_ROLE=api`) | Service | Container Apps (HTTP ingress, min 2 replicas) | Cloud Run service |
| Worker (`SERVICE_ROLE=worker`, 1 replica) | Service | Container Apps app, min = max = 1 replica, no ingress | Cloud Run service with `--min-instances=1 --max-instances=1 --no-cpu-throttling`, or a small GCE VM |
| Migrations (`SERVICE_ROLE=migrate`) | Pre-deploy command | Container Apps **job** run before each rollout | Cloud Run **job** run before each rollout |
| Website | Service | Container Apps (or Static Web Apps + container) | Cloud Run service |
| PostgreSQL | Railway Postgres + PITR | Azure Database for PostgreSQL **Flexible Server** (PITR built in, zone-redundant HA optional) | **Cloud SQL** for PostgreSQL (PITR, HA optional) |
| Redis | Railway Redis | **Azure Managed Redis** (new customers cannot create the older Azure Cache for Redis since April 2026) | Memorystore for Redis |
| Virus scanning | `clamav` service | Container Apps app (internal ingress) | Cloud Run service (internal) or GCE VM |
| File storage | S3-compatible bucket | Keep the S3-compatible bucket, or use Blob Storage through an S3 gateway (the app speaks S3) | Cloud Storage with **HMAC keys** and endpoint `https://storage.googleapis.com` (S3-compatible) |
| Nightly off-site backup | Cron service | Container Apps **scheduled job** | Cloud Run job + Cloud Scheduler |
| Secrets | Variables | Key Vault references | Secret Manager |

Keep the off-site backup bucket at a provider **other** than the new cloud, so the 3-2-1 rule still holds.

## Steps

1. **Build the target environment** with the services above. Copy every variable from deployment-railway.md §3,
   using the same `FIELD_ENCRYPTION_KEYS`, `APP_SECRET_KEY` and `SESSION_SECRET`. A new `FIELD_ENCRYPTION_KEYS` would
   make phone numbers and two-factor secrets unreadable.
2. **Rehearse:** restore last night's off-site backup into the new database (backup-restore.md "Railway lost"), run
   the `migrate` job, deploy, and test with the smoke test and a test purchase. Change nothing on Railway.
3. **Cut over** (about 30 minutes of read-only time):
   1. Set a maintenance window; turn off `DEPLOY_ENABLED`.
   2. Stop the Railway `worker`, then scale the Railway `api` to zero.
   3. Take a final dump: run the `db-backup` job once (or `pg_dump -Fc` directly) and restore it into the new
      database with `infra/backup/restore.sh`.
   4. Copy object storage if it is moving (`aws s3 sync` / `rclone sync`).
   5. Start the new `migrate` job, then `api`, `worker` and website.
   6. Change DNS for the website and `api.` domains to the new platform. Update the Paystack webhook URL if the
      host name changed.
   7. Run `python -m app.cli reconcile` on the new platform, then the smoke test.
4. **Point CI/CD at the new platform:** replace `infra/railway/deploy.sh` with the provider's step, for example
   `az containerapp update --image ghcr.io/…/backend:<sha>` or `gcloud run deploy --image …`. The `ci` workflow
   and every quality gate stay as they are.
5. Keep the Railway project, stopped, for two weeks as a fallback, then delete it.
