#!/usr/bin/env bash
# Writes a staging-like environment for CI containers to stdout. Every secret is random and thrown away with the run;
# nothing here is a real credential. APP_ENV=staging makes the production guards run (strong secrets, secure cookies,
# field encryption, rate limiting) while still allowing the fake payment provider and console email.
set -euo pipefail
rand() { openssl rand -hex 32; }
cat <<ENV
APP_ENV=staging
DATABASE_URL=${CI_DATABASE_URL:-postgresql://pz:pz@db:5432/pz}
REDIS_URL=${CI_REDIS_URL:-redis://redis:6379/0}
APP_SECRET_KEY=$(rand)
SESSION_SECRET=$(rand)
EMAIL_WEBHOOK_SECRET=$(rand)
FIELD_ENCRYPTION_KEYS=ci:$(openssl rand -base64 32)
COOKIE_SECURE=true
RATE_LIMIT_ENABLED=true
PAYMENT_PROVIDER=fake
EMAIL_PROVIDER=console
SMS_PROVIDER=none
STORAGE_BACKEND=local
FRONTEND_BASE_URL=http://localhost:3000
PUBLIC_BASE_URL=http://localhost:8000
ALLOWED_ORIGINS=http://localhost:3000
AGENTS_ENABLED=false
WEB_CONCURRENCY=1
ENV
