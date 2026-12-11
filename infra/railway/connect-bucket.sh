#!/usr/bin/env bash
# Connects a Railway Bucket to the api and worker services: copies its S3 credentials into their STORAGE_*
# variables without ever printing them, then redeploys both.
# Usage (from the repo, after `railway link`): infra/railway/connect-bucket.sh <bucket-name> [service ...]
set -euo pipefail
BUCKET="${1:?bucket name, see: railway bucket list}"; shift
SERVICES=("${@:-api}"); [ "$#" -eq 0 ] && SERVICES=(api worker)
RAILWAY="${RAILWAY:-railway}"
CREDS="$("$RAILWAY" bucket credentials --bucket "$BUCKET" --json)"
field() { printf '%s' "$CREDS" | python3 -c "import json,sys; print(json.load(sys.stdin)['$1'], end='')"; }

for svc in "${SERVICES[@]}"; do
  for pair in STORAGE_BACKEND=:s3 STORAGE_ADDRESSING_STYLE=:virtual STORAGE_ENDPOINT=endpoint STORAGE_BUCKET=bucketName \
              STORAGE_REGION=region STORAGE_ACCESS_KEY=accessKeyId STORAGE_SECRET_KEY=secretAccessKey; do
    key="${pair%%=*}"; src="${pair#*=}"
    if [[ "$src" == :* ]]; then value="${src#:}"; else value="$(field "$src")"; fi
    if printf '%s' "$value" | "$RAILWAY" variable set "$key" --stdin --service "$svc" --skip-deploys >/dev/null; then
      echo "$svc  $key  ok"
    else
      echo "$svc  $key  FAILED"; exit 1
    fi
  done
done
unset CREDS
for svc in "${SERVICES[@]}"; do "$RAILWAY" redeploy --service "$svc" --yes >/dev/null && echo "$svc  redeploying"; done
