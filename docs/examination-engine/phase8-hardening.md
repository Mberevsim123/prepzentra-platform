# Phase 8: test payments, phone screens, speed and hardening

**Status:** done on branch `examination-practice` on 2026-12-31, awaiting owner approval. Nothing has been pushed or deployed.

## Subscriptions with Paystack's test mode

Real calls to Paystack with the test key, no real money:

| Case | Result |
| --- | --- |
| Checkout opens Paystack's own page from the website | Pass |
| Returning without paying; declined card; forged webhook | No access |
| Paying ₦500 for a ₦1,500 plan | No access, and a case is opened for finance staff |
| Successful card | Access to that examination only, with a receipt |
| The same confirmation again | No second period |
| Customer never comes back to the site | Found by reconciliation; an early renewal adds a second period |
| Refund of one of two paid periods | Access was kept while Paystack was processing. When Paystack finished, the server recorded it by itself and ended one period; the other stayed active |

Charges were made through Paystack's API with its test cards. Typing a card on Paystack's page was not automated, because the page blocks automated browsers. The owner should do that once by hand.

A refund needs two people, except for the super admin, who may approve their own (owner's decision, 2026-12-31). The audit log records it.

## Screens

- One header for JAMB, WAEC and NECO, with tabs between them. Open subjects first; the rest fold into one line.
- An unfinished session is offered at the top of the page.
- During a question the phone shows only the question, the timer and a fixed bar: previous, question list, skip, check or next.
- Plans show the price per day. The assistant button no longer covers the Start button.

Checked in Chrome at 360, 390, 820 and 1280 px. Not checked on real phones, other browsers or with screen readers.

## Speed

Simulated phone on slow 4G with a processor four times slower. Seconds until the main content shows; one run each, so read differences under 0.3 s as noise.

| Page | Before | After |
| --- | --- | --- |
| Home | 2.1 | 1.6 |
| JAMB | 1.2 | 0.9 |
| Plans | 1.0, then the page jumped | 1.0 to 1.3, no jump |
| Sign in | 2.4 | 0.8 |

The photos are our own small copies, "₦" no longer downloads an 83 KB font, and logos load as they are needed. The website ran on this Mac, so the distance to a real server is not included.

## Security: found and fixed

1. **Limits stopped when Redis was down**, including the one on password guessing. They now continue inside the server.
2. **Sign-up was limited to 5 an hour per internet address.** Mobile networks and schools share addresses, so real candidates would have been refused. Address limits are now generous; strict limits are per email and account.
3. **A request could be sent very slowly to hold the server.** The body must now arrive within 30 seconds (uploads 5 minutes).
4. **No overall limit per address.** A flood is now refused before any database work, and connections are capped.
5. **Production could start without a trusted address header**, which let callers forge their address and dodge limits. It now refuses to start.
6. **The API's map could be published in production.** It is now off there.
7. **The deployment guide connected the app as the database owner.** The restricted login is now documented and separate from the migration login. With it, all purchase journeys pass, and deleting audit records, rewriting questions, dropping tables or changing permissions is refused.
8. **Pipeline actions were not fixed to exact versions**, so a hijacked action could have run in our pipeline. They are now pinned, Git credentials are not kept, and Dependabot proposes updates.
9. **Restoring an encrypted backup left the decrypted copy on disk.** It is now removed.

## Checks

| Check | Result |
| --- | --- |
| Every backend test | 668 tests: 667 passed in the full run. The catalogue speed test failed while three groups and a browser shared the machine, and passed twice alone |
| Every route refuses strangers; customers refused on every admin route | Pass |
| Purchase journeys with the restricted database login | 32 of 32 |
| Backup restored into an empty database and compared | Pass, unencrypted; the encrypted path passed on GitHub on 2026-12-31 |
| Known faults in dependencies | Website none. Backend two, `bleach` and `Pillow`, in functions we do not use and with no fixed release |
| Code security scan, lint, type check, production build | Pass |

## Added on 2026-12-31

- **Packages:** every backend package is at its newest compatible version and pinned with file fingerprints; production no longer installs test tools. Base images, pipeline tools and the website's packages are pinned too. Node moved to version 24. TypeScript 7 is left for later: it is a major change and only checks our code.
- **Encryption in transit:** see [encryption](../security/encryption.md).
- **Pipeline:** checks and four test parts run side by side, and a stuck test stops after two minutes.
- This Mac is too old for ready-made builds of the newest `cryptography`, `pypdfium2` and `argon2-cffi-bindings`. The pinned versions of those three are tested on GitHub only.

## GitHub Actions result, 2026-12-31

Commit `f6f2d98`: [all 13 jobs passed](https://github.com/Mberevsim123/prepzentra-platform/actions/runs/52868191948) in 4 min 38 s. `main` took about 6.5 minutes before the tests were split into four parallel parts. The run covers the full backend suite on the updated packages, migrations, code and package scans, secret scanning, the website build, container builds and scans, a start-up of the real containers, and an encrypted backup and restore.

## Limits

- No system can be promised free of vulnerabilities. An independent penetration test is still needed before large-scale sales.
- A large DDoS attack must be absorbed by an edge network such as Cloudflare: [setup and what to do under attack](../runbooks/edge-and-access.md).
- The proxy settings have not been run. The containers have run on GitHub only, because Docker is not available on this Mac.
- The remaining launch steps are in the [release checklist](phase7-release-readiness.md).
