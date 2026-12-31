# Deploying to Railway

How PrepZentra runs on Railway, how a change reaches production, and how to roll back.
Backups and disaster recovery: [backup-restore.md](backup-restore.md). Moving to Azure or Google Cloud later:
[cloud-migration.md](cloud-migration.md).

## 1. How a change reaches production

```
push to main ─► ci ──────────────────────────────────────────────► deploy
               backend   lint · tests + 80% coverage · agent         staging  ─► smoke test
                         security eval · migrations round-trip ·        │
                         production-guard check · bandit · pip-audit    ▼
               frontend  typecheck · production build · npm audit    approval (GitHub "production" environment)
               secrets   gitleaks                                       │
               images    build backend / web / db-backup ·              ▼
                         Trivy (HIGH/CRITICAL fail) · SBOM           production ─► smoke test
               container-smoke  the real images boot as api, worker,
                         web and migrate with staging guards on
               backup-drill     backup → encrypt → S3 → restore → verify
```

* `deploy.yml` starts only when **every** `ci` job passed for a push to `main`. Pull requests run `ci` only.
* Staging runs first; production waits for a required reviewer in the GitHub **production** environment.
* Each Railway service also has **Wait for CI** on, so Railway itself never deploys a red commit.
* The smoke test (`infra/smoke_test.sh`) checks API liveness and readiness, public endpoints, that `/me` refuses
  anonymous callers, the website's security headers, and the main pages.

## 2. Railway project layout (one project, two environments: `staging`, `production`)

| Service | Source | Settings |
|---|---|---|
| `api` | `backend/` (Dockerfile) | Variable `SERVICE_ROLE=api` · **Pre-deploy command** `/app/scripts/docker-entrypoint.sh` with `SERVICE_ROLE=migrate` → see below · Health check path `/health/ready` · Public domain `api.<your-domain>` · 2+ replicas once traffic grows |
| `worker` | `backend/` (Dockerfile) | `SERVICE_ROLE=worker` · **exactly 1 replica** (it also runs the schedules) · no public domain |
| `web` | `frontend/` (Dockerfile) | Public domain (Railway address, or `<your-domain>` later) · `NEXT_PUBLIC_*` variables (baked in at build) · `API_INTERNAL_URL` (runtime) |
| `Postgres` | Railway PostgreSQL template | Point-in-time recovery **on**, volume backups **on** (backup-restore.md) |
| `Redis` | Railway Redis template | Private network only |
| `clamav` | Docker image `clamav/clamav:1.4` | Private network only, 3 GB memory; the API reaches it at `clamav.railway.internal:3310` |
| `db-backup` | `infra/backup/` (Dockerfile) | **Cron schedule** `0 0 * * *` (01:00 Nigeria time) · no public domain · off-site copy (backup-restore.md) |

Storage for PDFs and images: a private bucket on S3-compatible storage (Railway Buckets, Cloudflare R2 or AWS S3),
set through `STORAGE_*`. Production refuses to start with local storage.

### Fixing “Railpack could not determine how to build the app”

If the build log lists `backend/` and `frontend/` together at the top level, Railway is building the repository
root instead of a service directory. In each GitHub-connected service, open **Settings → Source → Root Directory**
and set it to `/backend` for `api` and `worker`, or `/frontend` for `web`. The optional `db-backup` service uses
`/infra/backup`. Save the settings and redeploy the affected service. Each directory contains its own Dockerfile;
ensure the service uses the Dockerfile builder if a builder was explicitly configured. The API and worker also need
their respective `SERVICE_ROLE` variables as shown above.

The `start.sh not found` warning is a consequence of Railpack inspecting the wrong directory; adding a root
`start.sh` or `.dockerignore` does not configure these separate services. GitHub Actions already uploads each
service directory as the build root using `railway up --path-as-root`.

**Pre-deploy command for `api`** (Railway → api → Settings → Deploy → Pre-deploy command):

```
sh -c "SERVICE_ROLE=migrate /app/scripts/docker-entrypoint.sh"
```

It checks the settings, migrates and seeds, using `MIGRATION_DATABASE_URL` when that is set.

It runs once per deploy, in its own container, before traffic moves. If it fails, the deploy stops and the
previous version keeps serving. The `worker` service does **not** get a pre-deploy command.

`railway.json` (config as code) is deprecated by Railway, so these settings live in the dashboard and in this file.

### Google sign-in setup

Create a Google Cloud OAuth **Web application** client and configure its consent screen. Add the website origin as
an authorized JavaScript origin and add the exact callback URL as an authorized redirect URI. In same-origin mode A,
use `https://<web-domain>/api/v1/auth/google/callback`; the website proxy forwards the callback to the API. Set
`GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_CLIENT_SECRET`, and `GOOGLE_SIGNIN_REDIRECT_URI` on the `api` service,
and set `FRONTEND_BASE_URL` to the website origin. The callback must exactly match the Google Cloud setting.
Use separate OAuth clients for staging and production. These are sign-in credentials, separate from the Gmail API
credentials used for sending email. Google sign-in remains unavailable until all three variables are configured.
An existing verified account can be linked when Google is authoritative for its Gmail or Google Workspace address.
For other addresses, matching emails alone do not link accounts; users should use their existing sign-in method.

### Addresses: Railway addresses now, your own domain later

The login cookie is `SameSite=Lax`, so the browser only sends it when the page and the API are on the same site.
Two `*.up.railway.app` addresses are different sites, so the website must not call the API at its own Railway address.
Two modes solve this:

| Mode | Browser calls | When |
|---|---|---|
| **A. Through the website** (no domain needed) | `https://<web>.up.railway.app/api/v1/...`; the website forwards to the API over Railway's private network (`frontend/src/app/api/v1/[...path]/route.ts`) | Testing now, and fine for production too |
| **B. Own domain** | `https://api.<your-domain>/api/v1/...` directly | After you buy a domain: website `<your-domain>`, API `api.<your-domain>` |

Mode A keeps every security check: cookies stay HttpOnly, Secure and first-party, CSRF and origin checks run
as usual, and the API sees each visitor's real IP address, which the website passes on in `X-Real-IP`.

## 2a. Going live on Railway addresses (mode A, step by step)

1. **Create the project** and add **Postgres** and **Redis** from Railway's templates.
2. **Add a Bucket** (Railway → New → Bucket) for uploaded PDFs and images. The API and the worker are separate
   containers, so files must live in shared storage, not on a container's disk.
3. **Create the `api` service** from the GitHub repo, root directory `backend`. Settings:
   * Networking → **Generate domain** (used for health checks, the smoke test and the Paystack webhook).
   * Deploy → Pre-deploy command: `sh -c "SERVICE_ROLE=migrate /app/scripts/docker-entrypoint.sh"` (checks the settings, migrates, seeds)
   * Deploy → Health check path: `/health/ready`
4. **Create the `worker` service** from the same repo and root `backend`, with no domain and 1 replica.
5. **Create the `web` service** from the same repo, root directory `frontend`, then **Generate domain**. Note
   both addresses, e.g. `prepzentra-web.up.railway.app` and `prepzentra-api.up.railway.app`.
6. **Variables.** `WEB` below means `https://<web address>`:

   **`api` and `worker`** (put the shared ones in Project → Shared Variables):

   | Variable | Value |
   |---|---|
   | `SERVICE_ROLE` | `api` on the api service, `worker` on the worker service |
   | `APP_ENV` | `staging` while testing (all security guards on, Paystack **test** key and console email allowed). Use `production` when you go live with real payments |
   | `PORT` | `8000` (api only) |
   | `BIND_HOST` | `::` (api only; Railway's private network uses IPv6) |
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
   | `REDIS_URL` | `${{Redis.REDIS_URL}}` |
   | `APP_SECRET_KEY`, `SESSION_SECRET`, `EMAIL_WEBHOOK_SECRET` | Each `openssl rand -hex 32` |
   | `FIELD_ENCRYPTION_KEYS` | `k1:` followed by `openssl rand -base64 32`. Keep it safe; never change it |
   | `FRONTEND_BASE_URL`, `PUBLIC_BASE_URL` | `WEB` |
   | `ALLOWED_ORIGINS` | `WEB` |
   | `PAYMENT_CALLBACK_URL` | `WEB/checkout/complete` |
   | `COOKIE_SECURE`, `RATE_LIMIT_ENABLED` | `true`, `true` |
   | `SESSION_IDLE_MINUTES`, `SESSION_ABSOLUTE_HOURS` | Customer defaults are `44640` minutes and `744` hours (31 days); remove older overrides or update both values. Existing sessions keep their original absolute expiry |
   | `CLIENT_IP_HEADER` | `X-Real-IP` |
   | `PAYMENT_PROVIDER`, `PAYSTACK_SECRET_KEY` | `paystack`, your `sk_test_…` key |
   | `STORAGE_BACKEND`, `STORAGE_ENDPOINT`, `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`, `STORAGE_REGION`, `STORAGE_ADDRESSING_STYLE` | `s3`, the Bucket's credentials (Bucket → Credentials tab, or `railway bucket credentials`) and `virtual`. **Set them on `api` and `worker` alike**: without them the API stores files on its own disk, which the worker cannot read and which is wiped on redeploy |
   | `EMAIL_PROVIDER`, `EMAIL_API_FORMAT`, `EMAIL_API_URL`, `EMAIL_API_KEY`, `EMAIL_FROM` | `http`, `brevo`, `https://api.brevo.com/v3/smtp/email`, your Brevo API key, `PrepZentra <the address you verified in Brevo>`. **Railway blocks SMTP (Gmail) below the Pro plan**, so use an email API; on Pro, Gmail `SMTP_*` settings also work. **Google account:** `EMAIL_PROVIDER=gmail` sends through the Gmail API instead; see "Sending email from a Google account" below |
   | `AI_*`, provider keys, `AGENTS_ENABLED` | As in your local `.env` |

   **`web`:**

   | Variable | Value |
   |---|---|
   | `NEXT_PUBLIC_API_BASE_URL` | `/api/v1` |
   | `NEXT_PUBLIC_SITE_URL` | `WEB` |
   | `API_INTERNAL_URL` | `http://${{api.RAILWAY_PRIVATE_DOMAIN}}:8000` |
   | `NEXT_PUBLIC_SUPPORT_*` | Your contact details |

7. **Deploy** (Railway deploys on save; or push to `main` once the GitHub workflow is set up), then open `WEB`.
8. **Create your admin account:** api service → Shell → `python -m app.cli create-user you@example.com super_admin`.
9. **Paystack (test mode):** dashboard → Settings → API Keys & Webhooks → webhook URL
   `https://<api address>/api/v1/webhooks/paystack` (or `WEB/api/v1/webhooks/paystack`; both reach the API).
10. **For the deploy workflow:** set the GitHub variables `STAGING_API_URL` / `PRODUCTION_API_URL` to the API's
    address, `STAGING_WEB_URL` / `PRODUCTION_WEB_URL` to `WEB`, and `API_VIA_WEBSITE=true` so the smoke test also
    checks the proxy.

**Switching to your own domain later:** add `<your-domain>` to `web` and `api.<your-domain>` to `api` in
Railway, then update `FRONTEND_BASE_URL`, `PUBLIC_BASE_URL`, `ALLOWED_ORIGINS`, `PAYMENT_CALLBACK_URL` and
`NEXT_PUBLIC_SITE_URL` to the new addresses and redeploy. You can keep mode A (simplest) or switch the website to
`NEXT_PUBLIC_API_BASE_URL=https://api.<your-domain>/api/v1`.

## 3. Variables

Set these on Railway, per environment. Use Railway's **reference variables** for anything Railway already knows,
e.g. `DATABASE_URL=${{Postgres.DATABASE_URL}}` and `REDIS_URL=${{Redis.REDIS_URL}}`. Shared variables (Project →
Settings → Shared Variables) keep `api` and `worker` identical.

### `api` and `worker` (shared)

| Variable | Production value |
|---|---|
| `APP_ENV` | `production` (staging: `staging`) |
| `DATABASE_URL` | The restricted `prepzendra_app` login, see [edge-and-access.md](edge-and-access.md#2-give-the-app-a-restricted-database-login). `postgres://` URLs are converted automatically |
| `MIGRATION_DATABASE_URL` | `api` only: `${{Postgres.DATABASE_URL}}`, the owner login. Used by the pre-deploy step; removed before the server starts |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` |
| `APP_SECRET_KEY`, `SESSION_SECRET`, `EMAIL_WEBHOOK_SECRET` | Each `openssl rand -hex 32`, different per environment |
| `FIELD_ENCRYPTION_KEYS` | `k1:<openssl rand -base64 32>`. **Never change or lose it.** Rotation: secrets.md |
| `PUBLIC_BASE_URL` | `https://api.<your-domain>` |
| `FRONTEND_BASE_URL` | `https://<your-domain>` |
| `ALLOWED_ORIGINS` | `https://<your-domain>,https://www.<your-domain>` |
| `PAYMENT_CALLBACK_URL` | `https://<your-domain>/checkout/complete` |
| `COOKIE_SECURE` | `true` |
| `RATE_LIMIT_ENABLED` | `true` |
| `CLIENT_IP_HEADER` | `X-Real-IP` (Railway's edge sets it; stops callers forging their address to dodge rate limits). **Production will not start without it.** Behind Cloudflare use `CF-Connecting-IP`, see [edge-and-access.md](edge-and-access.md) |
| `PAYMENT_PROVIDER`, `PAYSTACK_SECRET_KEY` | `paystack`, `sk_live_…` (staging: `sk_test_…`) |
| `STORAGE_BACKEND`, `STORAGE_ENDPOINT`, `STORAGE_BUCKET`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`, `STORAGE_REGION` | `s3` and the bucket's details |
| `CLAMAV_HOST`, `CLAMAV_PORT` | `clamav.railway.internal`, `3310` |
| `EMAIL_PROVIDER` + `SMTP_*` or `EMAIL_API_*`, `EMAIL_FROM` | `smtp` or `http` |
| `SMS_PROVIDER`, `TERMII_*` | `termii` or `none` |
| `SELLER_NAME`, `SELLER_ADDRESS`, `SELLER_EMAIL`, `SELLER_TAX_ID`, `FINANCE_ALERT_EMAIL` | Printed on receipts and used for alerts |
| `AI_*`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `AGENTS_ENABLED`, `AGENT_DAILY_COST_LIMIT_USD` | As in `backend/.env.example` |
| `MONITORING_DSN` | Error tracking (optional) |
| `WEB_CONCURRENCY`, `API_MAX_CONNECTIONS` | `api` only: `2` (raise with memory); `1000` open connections per process, then callers are told to retry |

The `api` and `worker` services also need `SERVICE_ROLE` (`api` / `worker`). `PORT` is set by Railway.

The backend refuses to start in production with a weak or default secret, insecure cookies, no field encryption, no
rate limiting, a non-live Paystack key, local file storage, no virus scanner or a console email provider
(`python -m app.cli check-config` shows exactly what is wrong).

### `web`

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `https://api.<your-domain>/api/v1` |
| `NEXT_PUBLIC_SITE_URL` | `https://<your-domain>` |
| `NEXT_PUBLIC_SUPPORT_EMAIL`, `_PHONE`, `_WHATSAPP`, `_SMS`, `_HOURS` | Contact details shown on the site |

`NEXT_PUBLIC_*` values are compiled into the website, so changing one needs a redeploy, not just a restart.

### `db-backup`

See [backup-restore.md](backup-restore.md#setting-up-the-off-site-copy).

## 4. GitHub settings

**Environments** (Settings → Environments):

| Environment | Protection | Secrets | Variables |
|---|---|---|---|
| `staging` | none | `RAILWAY_TOKEN` (project token for the staging environment) | `STAGING_API_URL`, `STAGING_WEB_URL` |
| `production` | **Required reviewers** (the owner); branch `main` only | `RAILWAY_TOKEN` (project token for production) | `PRODUCTION_API_URL`, `PRODUCTION_WEB_URL` |
| `backup-drill` | branch `main` only | `BACKUP_READ_ACCESS_KEY_ID`, `BACKUP_READ_SECRET_ACCESS_KEY`, `BACKUP_GPG_PRIVATE_KEY`, `BACKUP_GPG_PASSPHRASE` | `BACKUP_S3_ENDPOINT`, `BACKUP_S3_BUCKET` |

Railway project tokens (Project → Settings → Tokens) are tied to one environment, which is why each GitHub
environment has its own.

**Repository variables** (Settings → Secrets and variables → Actions → Variables):

| Variable | Meaning |
|---|---|
| `DEPLOY_ENABLED` | `true` turns on deployment. Until then `deploy.yml` does nothing |
| `STAGING_ENABLED` | `true` once the staging environment exists. If not set, deploys go straight to the production approval |
| `PUBLISH_IMAGES` | `true` to also push versioned images to GitHub Container Registry (needed for a later move to Azure or Google Cloud) |
| `RAILWAY_BACKUP_SERVICE` | `db-backup` once that service exists, so deploys keep it up to date |
| `BACKUP_DRILL_ENABLED` | `true` once off-site backups run, to start the weekly restore drill |

**Branch protection on `main`:** require a pull request, and require the checks `backend`, `frontend`,
`secret scanning`, `images`, `container-smoke` and `backup-drill` (`backend` is green only when all four test parts are) to pass.

## 5. First deployment checklist

1. Create the Railway project, `production` environment and the services in section 2; add the custom domains.
2. Enable Postgres point-in-time recovery and volume backups (backup-restore.md).
3. Set every variable in section 3. Run the API's pre-deploy command once by deploying.
4. Create the first super admin: Railway → api → **Shell**: `python -m app.cli create-user you@example.com super_admin`
   (it prompts for the password; never put a password in a Railway variable).
5. Set the Paystack webhook to `https://api.<your-domain>/api/v1/webhooks/paystack` and the callback URL.
6. Add the GitHub environments, secrets and variables (section 4), then set `DEPLOY_ENABLED=true`.
7. Push to `main` (or Actions → deploy → Run workflow) and approve the production job.
8. Archive test materials (e.g. "Paystack test pack") and change any development passwords.

## 6. Rollback

| Situation | Action |
|---|---|
| Bad release, no schema change | Railway → service → Deployments → **Redeploy** on the previous one (seconds). Do `api`, `worker` and `web` together |
| Rebuild an older commit through the pipeline | Actions → deploy → Run workflow → `ref` = the good commit SHA (tick `skip_staging` only in an emergency) |
| Release with a migration | Migrations are expand-then-contract, so the previous release still works on the new schema: redeploy it as above. Run `alembic downgrade` only for migrations marked reversible |
| Data damaged | Point-in-time restore (backup-restore.md), then `python -m app.cli reconcile` to re-apply Paystack payments made since |

## 7. Day-to-day

* Logs: Railway → service → Logs (JSON lines with `correlation_id`; search by it from an error report).
* Shell: Railway → service → Shell, or `railway ssh --service api`.
* One-off commands: `python -m app.cli reconcile`, `python -m app.cli drain-outbox`, `python -m app.cli check-config`.
* Scaling: raise `api` replicas freely. Keep `worker` at one replica; for more throughput switch to Celery
  (`SERVICE_ROLE=celery-worker` with any number of replicas, plus exactly one `celery-beat`, and set `CELERY_BROKER_URL`).

## Sending email from a Google account (Gmail API)

Railway blocks SMTP below the Pro plan, but the Gmail API works over HTTPS. One-time setup (about 10 minutes):

1. Google Cloud Console (console.cloud.google.com) → create a project, e.g. "PrepZentra email".
2. **APIs & Services → Library → Gmail API → Enable.**
3. **OAuth consent screen:** User type **External**; app name PrepZentra; your email as support and developer
   contact. Add the scope `https://www.googleapis.com/auth/gmail.send`. Add your Gmail address as a test user, then
   click **Publish app** (status "In production"). In "Testing" status Google expires the token after 7 days.
   Google will show "Google hasn't verified this app" when you sign in: it is your own app, so choose
   **Advanced → Go to PrepZentra**.
4. **Credentials → Create credentials → OAuth client ID → Desktop app.** Download the JSON file.
5. On your computer, from `backend/` (after `railway link`):
   ```bash
   python scripts/gmail_authorize.py ~/Downloads/client_secret_XXXX.json \
     --railway api,worker --sender "PrepZentra <you@gmail.com>" --test-to you@gmail.com
   ```
   Sign in with the same Google account and allow "Send email on your behalf". The script sends a test email,
   stores `EMAIL_PROVIDER=gmail`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN` and `EMAIL_FROM`
   on both services without printing them, and redeploys.
6. Delete the downloaded JSON file. Gmail sends up to about 500 emails a day from a personal account.

To revoke access later: https://myaccount.google.com/permissions → PrepZentra → Remove access.

