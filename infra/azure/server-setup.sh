#!/usr/bin/env bash
# Runs ON the Azure server, as root: first installation and every later update. Safe to repeat.
#   SITE_HOST=<name>.<region>.cloudapp.azure.com ./server-setup.sh
# Secrets are created once, here, in /etc/prepzentra (root only). They are never printed.
set -euo pipefail
cd "$(dirname "$0")"
: "${SITE_HOST:?the address of the site}"
export SITE_HOST
CONF=/etc/prepzentra
umask 077

if ! docker compose version >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q docker.io docker-compose-v2 docker-buildx unattended-upgrades  # security updates install themselves
fi

mkdir -p "$CONF"
if [ ! -f "$CONF/app.env" ]; then
  if [ -z "${PAYSTACK_SECRET_KEY:-}" ]; then
    read -rsp "Paste the Paystack TEST secret key (sk_test_...), then press Enter. It stays hidden: " PAYSTACK_SECRET_KEY; echo
  fi
  case "$PAYSTACK_SECRET_KEY" in sk_test_*) ;; *) echo "That is not a test key. This is a test site, so a live key is refused."; exit 1 ;; esac
  owner=$(openssl rand -hex 24); app=$(openssl rand -hex 24)
  printf 'POSTGRES_USER=owner\nPOSTGRES_DB=prepzentra\nPOSTGRES_PASSWORD=%s\n' "$owner" > "$CONF/postgres.env"
  printf 'MIGRATION_DATABASE_URL=postgresql://owner:%s@postgres:5432/prepzentra\n' "$owner" > "$CONF/owner.env"
  printf '%s' "$app" > "$CONF/app-db-password"
  cat > "$CONF/app.env.new" <<ENV
APP_ENV=staging
DATABASE_URL=postgresql://prepzendra_app:$app@postgres:5432/prepzentra
REDIS_URL=redis://redis:6379/0
APP_SECRET_KEY=$(openssl rand -hex 32)
SESSION_SECRET=$(openssl rand -hex 32)
EMAIL_WEBHOOK_SECRET=$(openssl rand -hex 32)
FIELD_ENCRYPTION_KEYS=k1:$(openssl rand -base64 32)
COOKIE_SECURE=true
RATE_LIMIT_ENABLED=true
CLIENT_IP_HEADER=X-Real-IP
PAYMENT_PROVIDER=paystack
PAYSTACK_SECRET_KEY=$PAYSTACK_SECRET_KEY
EMAIL_PROVIDER=console
SMS_PROVIDER=none
STORAGE_BACKEND=local
CLAMAV_HOST=clamav
CLAMAV_PORT=3310
FRONTEND_BASE_URL=https://$SITE_HOST
PUBLIC_BASE_URL=https://$SITE_HOST
ALLOWED_ORIGINS=https://$SITE_HOST
PAYMENT_CALLBACK_URL=https://$SITE_HOST/checkout/complete
AGENTS_ENABLED=false
OPENAI_MODEL=gpt-5.4
WEB_CONCURRENCY=2
ENV
  mv "$CONF/app.env.new" "$CONF/app.env"
fi

docker compose build
docker compose up -d --wait postgres redis
docker compose run --rm migrate
# The app signs in with a restricted login that cannot change the schema or alter payment and audit records.
owner_sql() { docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U owner -d prepzentra; }
owner_sql < ../db/least_privilege.sql
printf "ALTER ROLE prepzendra_app PASSWORD '%s';\n" "$(cat "$CONF/app-db-password")" | owner_sql
CADDYFILE_VERSION=$(sha256sum Caddyfile | cut -c1-16)  # a changed Caddyfile restarts the proxy; an unchanged one does not
export CADDYFILE_VERSION
docker compose up -d --remove-orphans
docker image prune -f >/dev/null

if [ "$SITE_HOST" = localhost ]; then  # the automatic check on GitHub: trust Caddy's own certificate
  for _ in $(seq 1 30); do docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt "$CONF/root.crt" 2>/dev/null && break; sleep 2; done
  export CURL_CA_BUNDLE="$CONF/root.crt"
fi
SMOKE_PROXY=true bash ../smoke_test.sh "https://$SITE_HOST" "https://$SITE_HOST"
echo "The site is running at https://$SITE_HOST"
