#!/usr/bin/env bash
# Usage: infra/deploy.sh <staging|production> <image>
# Order: (1) pre-deploy backup  (2) migrations (one-shot job)  (3) RBAC seed  (4) rolling restart api/worker/scheduler
# Rollback: redeploy the previous image tag; run `alembic downgrade <rev>` only for migrations documented as reversible.
set -euo pipefail
ENVIRONMENT="${1:?environment}"; IMAGE="${2:?image}"
echo "Deploying ${IMAGE} to ${ENVIRONMENT}"
: "${DEPLOY_HOOK:?DEPLOY_HOOK must be provided by the CI environment}"
# The hook is provider-specific (e.g. a platform API or an SSH-triggered script on the host). It must:
#   run   infra/backup/backup.sh            (pre-deploy snapshot)
#   run   docker run --rm $IMAGE sh -c "alembic upgrade head && python -m app.cli seed"
#   roll  api → worker → scheduler to $IMAGE, waiting for /health/ready between replicas
curl -fsS -X POST -H "Content-Type: application/json" \
  --data "{\"environment\":\"${ENVIRONMENT}\",\"image\":\"${IMAGE}\"}" "${DEPLOY_HOOK}"
