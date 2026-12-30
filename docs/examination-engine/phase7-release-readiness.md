# Phase 7: final checks and release checklist

**Status:** checks done on branch `examination-practice` on 2026-12-30, awaiting owner approval. Nothing has been pushed or deployed.

## What was checked

| Check | Result |
| --- | --- |
| Every backend test | All 661 passed; 91% of the code covered |
| Buying a PDF: upload, publish, pay, receipt, download, refund | 23 of 23 checks |
| Buying a subscription: plan, pay, access, receipt, refund | 9 of 9 checks |
| Buying a PDF on the website in Chrome at phone width | Works from basket to library |
| Upgrading a database at release `0018` that holds a sale and a refund | 500 rows in 63 tables compared, none changed |
| All migrations up, down and up again | Pass; models and database match |
| AI agent security check | Pass |
| Lint, frontend type check, production build | Pass |
| Security scan of our code | Pass |
| Known faults in dependencies | None in the website; two in the backend that do not affect us, see below |

The journeys ran against separate API, worker and website processes with a simulated Paystack: `backend/scripts/e2e_acceptance.py`.

The tests ran in groups, not in one command. The first full run was started before the fixes below; afterwards the concurrency, settings, sign-in, abuse, agent, practice and download tests were run again.

## Found and fixed

1. **Tests could hang for good.** Concurrency tests shared one fake Redis client between ten event loops, which sometimes lost a wake-up. Reproduced in 2 of 60 rounds, and in 0 of 300 after the fix (`backend/tests/fake_redis.py`). Production has one loop per process and is not affected.
2. **Production accepted a `localhost` website address.** Google sign-in, email links and the return from Paystack would then lead nowhere. Production now refuses to start if `FRONTEND_BASE_URL` or `PAYMENT_CALLBACK_URL` is not a real address.
3. **CI would have failed** on a false alarm in the code scan (now marked) and on two dependency advisories with no fixed release: `bleach` (email linking) and `Pillow` (ImageMath). The app uses neither function. CI ignores exactly these two; remove each exception when a fix is released.
4. **The acceptance script was out of date** on file scanning and receipt numbers. It now also covers subscriptions.

## Before deploying

1. Confirm that production's database is at migration `0018` or earlier. If it is later, stop.
2. Take a backup and check that it restores: [backup runbook](../runbooks/backup-restore.md).
3. On **both** the api and worker services, set `FRONTEND_BASE_URL` and `PAYMENT_CALLBACK_URL` to the live website. Without them the new release will not start.
   Also set `CLIENT_IP_HEADER`, and follow [edge and access](../runbooks/edge-and-access.md).
4. Check `SELLER_NAME`, `SELLER_ADDRESS` and `SELLER_EMAIL`. They are printed on receipts, and the default name is spelled "PrepZendra".
5. Deploy to a test server first: [deployment runbook](../runbooks/deployment-railway.md). CI has not run on this branch; its container and backup checks need GitHub.
6. On the test server, repeat the load test from [phase 5](phase5-performance-security.md). Laptop figures do not predict the server's.

To go back after deploying, redeploy the previous release and keep the database as it is. Do not downgrade the database once subscriptions are sold: that deletes them. Whether the previous release runs on the new database has not been tested, so try it on the test server.

## Before selling subscriptions

1. Agree the refund wording for subscriptions and publish it. The present policy covers downloads only.
2. Check the NECO subject list against neco.gov.ng.
3. Add credit to Anthropic or OpenAI, replace the retired `gpt-5` in `OPENAI_MODEL`, and repeat the [small trial](phase3-trial.md). Then switch on one subject and read a sample.
4. Create and approve the plans.
5. Make one real, low-value payment and refund it.
6. Get legal advice on candidates under 18.

## Not checked

Real Paystack, the production server or database, speed on real hardware, real phones, browsers other than Chrome, and screen readers.
