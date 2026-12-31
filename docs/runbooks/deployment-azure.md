# Test site on Azure

Runs all of PrepZentra on one Azure server, started fresh. For testing with the free credit, not for real customers:
payments use Paystack's test mode, and one server has no standby.

## Cost

Azure's published prices on 2026-12-31 for South Africa North, before tax and data transfer:

| Item | US$ a month |
| --- | --- |
| Server, 2 processors and 8 GB (`B2as_v2` or similar) | 71 to 86 |
| 64 GB disk | about 7, plus small usage charges |
| Internet address | a few dollars; check the price calculator |

One month should fit in the US$200 credit. Stopping the server when nobody is testing stops the server charge.

## Before you start

1. Create the Azure **free account** and choose the free trial, not pay-as-you-go.
2. In **Cost Management → Budgets**, create a budget of US$100 with an email alert at 80%.
3. Copy the **test** secret key from Paystack → Settings → API Keys (`sk_test_...`).

## Set up

Open [Cloud Shell](https://shell.azure.com) and choose **Bash**. On "Getting started", choose **No storage account
required**, pick your subscription, then **Apply**. Cloud Shell then forgets its files when it closes: on the next visit,
repeat the first two commands below, and the script gives the server a new key by itself. Then:

```bash
git clone https://github.com/Mberevsim123/prepzentra-platform.git
cd prepzentra-platform
SITE_NAME=prepzentra ./infra/azure/azure.sh create
./infra/azure/azure.sh deploy
./infra/azure/azure.sh admin you@example.com
```

- `SITE_NAME` becomes the address, `https://SITE_NAME.southafricanorth.cloudapp.azure.com`. If the name is taken, choose
  another. If Azure refuses every server size, run `azure.sh delete` and try again with `REGION=northeurope` in front of `create`. West Europe
  does not accept new customers.
- `deploy` asks for the Paystack test key. It stays hidden, is stored only on the server, and a live key is refused.
- `admin` creates the super admin and asks for a password.
- In Paystack → Settings → API Keys, set the **test** webhook URL to `https://YOUR-ADDRESS/api/v1/webhooks/paystack`.

## Settings

Azure does not fill in any settings. `deploy` creates the database, Redis, encryption, session and address settings on the
server. Files are kept on the server's disk, so the test site needs no storage keys. Add the rest yourself:

| Setting | Needed for |
| --- | --- |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY` | AI features. Question generation needs two different providers: one writes, another checks |
| `AI_ENABLED` = `true`, `AI_PROVIDER` = `gateway` | Small AI helpers for staff, such as suggested tags |
| `AGENTS_ENABLED` = `true` | The assistant and question generation. This spends AI credit, up to the daily limit |
| `GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_CLIENT_SECRET`, `GOOGLE_SIGNIN_REDIRECT_URI` | Google sign-in: all three. The last is `https://YOUR-ADDRESS/api/v1/auth/google/callback`, and must also be listed in Google Cloud |

Encryption and database settings cannot be changed this way, because a mistake would make saved data unreadable.

## Day to day

| Command | What it does |
| --- | --- |
| `azure.sh deploy` | Installs the version in your folder. Run `git pull` first. Data and secrets are kept |
| `azure.sh set NAME` | Adds or changes one setting, such as `GEMINI_API_KEY`. It asks for the value, keeps it hidden and restarts the app |
| `azure.sh settings` | Lists which settings are filled in, without their values |
| `azure.sh logs` | Shows what the site is doing. Emails are not sent on the test site; they appear here |
| `azure.sh stop` / `start` | Stops and starts the server |
| `azure.sh delete` | Removes the server **and all its data**, after asking |

## What protects it

- Only the website's ports are open. Server sign-in needs your key, and only from the address you last used.
- HTTPS certificates renew themselves. The database, Redis and virus scanner cannot be reached from the internet.
- The app uses the restricted database login. Ubuntu installs its security updates itself.
- Search engines are told not to list the site.

## Before real customers

This setup has no off-site backups and no standby, and sends no emails. For live use, follow
[cloud-migration.md](cloud-migration.md): managed PostgreSQL, an S3-compatible file store, off-site backups, an email
provider, Cloudflare in front, and Paystack's live key.
