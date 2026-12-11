#!/usr/bin/env bash
# Deploys the checked-out commit to one Railway environment.
# Needs RAILWAY_TOKEN (a project token, which Railway scopes to a single environment) and RAILWAY_ENVIRONMENT.
# Service names can be overridden with RAILWAY_API_SERVICE, RAILWAY_WORKER_SERVICE and RAILWAY_WEB_SERVICE.
#
# Order matters:
#   1. api    – its pre-deploy command (check-config → alembic upgrade head → seed) migrates the database;
#               Railway only switches traffic once /health/ready passes, and a failed migration blocks the deploy.
#   2. worker – picks up the same code after the schema is in place (one replica: it also runs the schedules).
#   3. web    – the website last, so it never calls an API that does not exist yet.
set -euo pipefail
: "${RAILWAY_TOKEN:?RAILWAY_TOKEN is not set (add it to the GitHub environment's secrets)}"
: "${RAILWAY_ENVIRONMENT:?RAILWAY_ENVIRONMENT is not set}"
API="${RAILWAY_API_SERVICE:-api}"
WORKER="${RAILWAY_WORKER_SERVICE:-worker}"
WEB="${RAILWAY_WEB_SERVICE:-web}"

up() {  # up <directory> <service>
  echo "::group::Deploying $1 to service '$2' in '${RAILWAY_ENVIRONMENT}'"
  railway up "$1" --path-as-root --service "$2" --environment "${RAILWAY_ENVIRONMENT}" --ci \
    --message "${GITHUB_SHA:-manual} via GitHub Actions run ${GITHUB_RUN_ID:-local}"
  echo "::endgroup::"
}

up backend "$API"
up backend "$WORKER"
up frontend "$WEB"
# The nightly off-site backup job (a Railway cron service). Deployed only once it has been created.
if [ -n "${RAILWAY_BACKUP_SERVICE:-}" ]; then up infra/backup "$RAILWAY_BACKUP_SERVICE"; fi
echo "Deployed to ${RAILWAY_ENVIRONMENT}"
