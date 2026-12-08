# Deployment and Rollback

## Release path (plan §21.3)
feature branch → PR → CI (`.github/workflows/ci.yml`) → human review (Simon) → merge → image built and pushed →
**staging** (migrate + seed + rolling restart + smoke test) → acceptance (`scripts/e2e_acceptance.py`) →
**production** (protected GitHub environment; Simon approves) → smoke test.

## Processes
| Role | Command |
|---|---|
| migrate (one-shot, before rollout) | `alembic upgrade head && python -m app.cli seed` |
| api | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --workers 4` |
| worker | `celery -A app.workers.celery_app:celery worker --concurrency=4 --max-tasks-per-child=200` |
| scheduler (exactly one) | `celery -A app.workers.celery_app:celery beat` |
| broker-less alternative | `python -m app.workers.runner` (worker + scheduler in one process) |

Before every production deploy: `python -m app.cli check-config` with production env, `infra/backup/backup.sh`.

## Migration policy
* Expand → migrate → contract. A release must run against both the previous and new schema during rolling restarts.
* Migrations are validated in CI (upgrade → downgrade → upgrade, `scripts/check_migrations.py` for drift).
* Financial tables are never dropped by a downgrade in production; rollback of data-bearing migrations = restore.

## Rollback
1. **Application rollback (default):** redeploy the previous image tag via `infra/deploy.sh <env> <previous-image>`.
   Schema changes are backward compatible by policy, so no database action is needed.
2. **Migration rollback (reversible migrations only):** `alembic downgrade <previous_revision>` on the release job.
3. **Data rollback:** restore the pre-deploy backup (backup-restore.md), then run reconciliation
   (`python -m app.cli reconcile`) so payments made since the backup are re-applied from Paystack.

Rehearsed in Sprint 6 (see `docs/acceptance-report.md`): downgrade 0003→0002→head on a restored copy, drift check,
restore verification.
