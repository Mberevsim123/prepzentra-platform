# Deployment and Rollback

The hosting-specific steps (services, variables, GitHub settings) are in
[deployment-railway.md](deployment-railway.md). Moving to Azure or Google Cloud: [cloud-migration.md](cloud-migration.md).

## Release path
feature branch → PR → CI (`.github/workflows/ci.yml`: tests, coverage, security scans, image scans, a production-like
container boot and a backup drill) → human review → merge → **staging** (migrate + seed via the pre-deploy command,
rolling restart, smoke test) → acceptance (`scripts/e2e_acceptance.py`) → **production** (protected GitHub
environment; the owner approves) → smoke test.

## Processes
One image runs every role, chosen with `SERVICE_ROLE` (`backend/scripts/docker-entrypoint.sh`):

| `SERVICE_ROLE` | Runs |
|---|---|
| `migrate` (one-shot, before rollout) | `check-config`, `alembic upgrade head`, `seed` |
| `api` (default) | uvicorn on `$PORT`, `$WEB_CONCURRENCY` workers, proxy headers on |
| `worker` (exactly one replica) | `python -m app.cli worker`: outbox, reconciliation, schedules and agents in one process |
| `celery-worker` / `celery-beat` (exactly one beat) | Scale-out alternative to `worker`, with a Redis broker |

Before every production deploy the platform runs `check-config` (the `migrate` role); point-in-time recovery covers
the moment just before the release (backup-restore.md).

## Migration policy
* Expand → migrate → contract. A release must run against both the previous and new schema during rolling restarts.
* Migrations are validated in CI (upgrade → downgrade → upgrade, `scripts/check_migrations.py` for drift).
* Financial tables are never dropped by a downgrade in production; rollback of data-bearing migrations = restore.

## Rollback
1. **Application rollback (default):** redeploy the previous release (Railway → Deployments → Redeploy, or the
   deploy workflow with an earlier commit SHA; deployment-railway.md §6).
   Schema changes are backward compatible by policy, so no database action is needed.
2. **Migration rollback (reversible migrations only):** `alembic downgrade <previous_revision>` on the release job.
3. **Data rollback:** restore the pre-deploy backup (backup-restore.md), then run reconciliation
   (`python -m app.cli reconcile`) so payments made since the backup are re-applied from Paystack.

Rehearsed in Sprint 6 (see `docs/acceptance-report.md`): downgrade 0003→0002→head on a restored copy, drift check,
restore verification.
