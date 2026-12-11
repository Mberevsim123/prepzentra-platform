#!/usr/bin/env bash
# Post-deploy smoke test.
# Usage: infra/smoke_test.sh <api-base-url> [web-base-url]
#   e.g. infra/smoke_test.sh https://api.prepzentra.ng https://prepzentra.ng
# SMOKE_PROXY=true also checks the API through the website's own /api/v1 proxy (platform-address mode).
set -euo pipefail
API="${1:?api base url}"
WEB="${2:-}"

echo "waiting for ${API} to become ready"
for i in $(seq 1 36); do
  if curl -fsS "${API}/health/ready" >/dev/null 2>&1; then break; fi
  [ "$i" = 36 ] && { echo "API never became ready"; exit 1; }
  sleep 5
done
curl -fsS "${API}/health/live" | grep -q alive
curl -fsS "${API}/health/ready" | grep -q '"ready"'
curl -fsS "${API}/api/v1/categories" >/dev/null
curl -fsS "${API}/api/v1/products" >/dev/null
code=$(curl -s -o /dev/null -w '%{http_code}' "${API}/api/v1/me")
[ "$code" = "401" ] || { echo "expected 401 from /api/v1/me, got $code"; exit 1; }
echo "API smoke test passed for ${API}"

if [ -n "$WEB" ]; then
  for i in $(seq 1 24); do
    if curl -fsS -o /dev/null "${WEB}/"; then break; fi
    [ "$i" = 24 ] && { echo "website never answered"; exit 1; }
    sleep 5
  done
  headers=$(curl -fsS -D - -o /dev/null "${WEB}/")
  for h in content-security-policy x-content-type-options x-frame-options referrer-policy; do
    echo "$headers" | grep -qi "^${h}:" || { echo "website is missing the ${h} header"; exit 1; }
  done
  for path in /materials /about /blog /login /robots.txt /sitemap.xml; do
    code=$(curl -s -o /dev/null -w '%{http_code}' "${WEB}${path}")
    [ "$code" = "200" ] || { echo "expected 200 from ${path}, got ${code}"; exit 1; }
  done
  if [ "${SMOKE_PROXY:-false}" = "true" ]; then
    curl -fsS "${WEB}/api/v1/categories" >/dev/null || { echo "website API proxy failed"; exit 1; }
    code=$(curl -s -o /dev/null -w '%{http_code}' "${WEB}/api/v1/me")
    [ "$code" = "401" ] || { echo "expected 401 from ${WEB}/api/v1/me, got ${code}"; exit 1; }
    echo "website API proxy passed"
  fi
  echo "website smoke test passed for ${WEB}"
fi
