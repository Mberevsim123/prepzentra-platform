#!/bin/sh
# One image, every role. The platform picks the role with SERVICE_ROLE (Railway service variable, Azure Container
# Apps / Cloud Run env var, docker compose environment). An explicit command still wins: `docker run IMAGE alembic ...`.
#   api        HTTP API (uvicorn) on $BIND_HOST:$PORT (BIND_HOST=:: also listens on IPv6, e.g. Railway private network)
#   worker     single-process job runner: outbox, reconciliation, schedules, agents  (run exactly ONE replica)
#   migrate    alembic upgrade head + RBAC/agent seed, then exit   (use as the platform's pre-deploy command)
#   celery-worker / celery-beat   the scale-out alternative to `worker` (Redis broker)
set -eu

if [ "$#" -gt 0 ]; then
  exec "$@"
fi

case "${SERVICE_ROLE:-api}" in
  api)
    unset MIGRATION_DATABASE_URL  # the owner login is for migrations only; the server never sees it
    exec uvicorn app.main:app --host "${BIND_HOST:-0.0.0.0}" --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips "*" \
      --workers "${WEB_CONCURRENCY:-2}" --no-server-header \
      --limit-concurrency "${API_MAX_CONNECTIONS:-1000}" --timeout-graceful-shutdown 30
    ;;
  worker)
    unset MIGRATION_DATABASE_URL
    exec python -m app.cli worker
    ;;
  migrate)
    export DATABASE_URL="${MIGRATION_DATABASE_URL:-$DATABASE_URL}"
    python -m app.cli check-config
    alembic upgrade head
    exec python -m app.cli seed
    ;;
  celery-worker)
    exec celery -A app.workers.celery_app:celery worker --loglevel=INFO --concurrency="${WORKER_CONCURRENCY:-4}" \
      --max-tasks-per-child=200
    ;;
  celery-beat)
    exec celery -A app.workers.celery_app:celery beat --loglevel=INFO --schedule=/tmp/celerybeat-schedule
    ;;
  *)
    echo "unknown SERVICE_ROLE '${SERVICE_ROLE}' (api | worker | migrate | celery-worker | celery-beat)" >&2
    exit 64
    ;;
esac
