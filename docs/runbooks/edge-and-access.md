# Edge protection and restricted access

The code refuses bad and excessive requests cheaply, but it cannot absorb a large network attack: that traffic fills
the connection before our code runs. Steps 1 to 3 need your accounts, so they are done by hand, before launch.

## 1. Put an edge network in front (DDoS)

1. Add the domain to Cloudflare (or a similar service). Proxy the website's record (orange cloud). SSL mode **Full (strict)**.
2. Set `CLIENT_IP_HEADER=CF-Connecting-IP` on `api` and `worker`.
3. **Close the way round it.** Serve the API through the website (`NEXT_PUBLIC_API_BASE_URL=/api/v1`), then remove the
   public domain of the `api` service, and the Railway-generated domain of `web`. If either stays reachable directly,
   a caller can skip Cloudflare and forge `CF-Connecting-IP`. Point the Paystack webhook, the health check and the
   smoke test at the website's address.
4. Turn on the managed firewall rules and bot protection. **Skip both** for `/api/v1/webhooks/*`: Paystack is a
   machine, and a challenge would stop payments being confirmed by webhook (the reconciliation job would still find them).
5. Add a rate rule for `/api/v1/auth/*`, for example 60 requests a minute from one address. Do not go much lower:
   Nigerian mobile networks and schools put many candidates behind one address.
6. Do not cache `/api/*`, `/account/*`, `/admin/*`, `/checkout/*` or `/practice/*`.

On your own server instead of Railway, use `infra/nginx/prepzendra.conf` and let the firewall accept only the edge
network's address ranges.

## 2. Give the app a restricted database login

With this login a break-in through the app cannot drop tables, change the audit trail, rewrite question history, delete
orders, payments or subscriptions, or give anyone a role's permissions.

1. As the owner, on the live database: `psql "$OWNER_URL" -f infra/db/least_privilege.sql`
2. `ALTER ROLE prepzendra_app PASSWORD '…';` with a new random password, stored in the password manager.
3. On `api` and `worker`, set `DATABASE_URL` to the `prepzendra_app` login. On `api`, set `MIGRATION_DATABASE_URL` to
   the owner's, and the pre-deploy command to `sh -c "SERVICE_ROLE=migrate /app/scripts/docker-entrypoint.sh"`.
4. `db-backup` keeps the owner login: a backup must read everything.
5. Check: `psql "$APP_URL" -c "delete from audit_events"` must answer "permission denied".

## 3. Accounts

Turn on two-factor sign-in for GitHub, Railway, Cloudflare, Paystack, the domain registrar and email. Whoever controls
one of these can go round every protection in the code. The super admin signs in to PrepZentra without two-factor, by
the owner's decision, so that password must be long, unique and kept in a password manager.

## Under attack

1. Cloudflare → **Under Attack Mode**. Check that Paystack's webhooks still arrive.
2. Look for the pattern in the API logs: `rate_limited`, 429 and 408 answers, one path or one country. Block it at the edge.
3. If the API is still overloaded, lower `ADDRESS_REQUESTS_PER_MINUTE` and redeploy, then add an `api` replica.
4. When it is over, run `python -m app.cli reconcile` so no payment made during the attack is missed.
5. Follow [incident-response.md](incident-response.md) if any data may have been read.
