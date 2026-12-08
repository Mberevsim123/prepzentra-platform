#!/usr/bin/env bash
# Post-deploy smoke test. Usage: infra/smoke_test.sh https://api.example.ng
set -euo pipefail
BASE="${1:?base url}"
for i in $(seq 1 30); do
  if curl -fsS "${BASE}/health/ready" >/dev/null; then break; fi
  sleep 5
done
curl -fsS "${BASE}/health/live" | grep -q alive
curl -fsS "${BASE}/health/ready" | grep -q '"ready"'
curl -fsS "${BASE}/api/v1/categories" >/dev/null
code=$(curl -s -o /dev/null -w '%{http_code}' "${BASE}/api/v1/me")
[ "$code" = "401" ] || { echo "expected 401 from /me, got $code"; exit 1; }
echo "smoke test passed for ${BASE}"
