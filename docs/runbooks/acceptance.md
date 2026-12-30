# Running API Acceptance Tests Against Staging

The acceptance script drives the complete business workflow over real HTTP against a running deployment with
separate API, worker and payment-sandbox processes.

```bash
cd backend
# 1. Paystack-compatible sandbox (exercises the real PaystackProvider HTTP adapter)
PAYSTACK_SECRET_KEY=sk_test_staging WEBHOOK_URL=https://staging-api…/api/v1/webhooks/paystack \
  uvicorn scripts.mock_paystack:app --port 8099
# 2. API + worker configured with PAYMENT_PROVIDER=paystack PAYSTACK_BASE_URL=http://<sandbox>:8099
# 3. Accounts
export PZ_NEW_PASSWORD='Acceptance-Pass-2026!'
for u in "editor@acceptance.example.com editor" "publisher@acceptance.example.com publisher" \
         "finance1@acceptance.example.com finance_officer" "finance2@acceptance.example.com finance_officer" \
         "owner@acceptance.example.com super_admin" \
         "customer@acceptance.example.com" "candidate@acceptance.example.com"; do python -m app.cli create-user $u; done
# 4. Run
BASE_URL=https://staging-api… PAYSTACK_MOCK=http://<sandbox>:8099 python scripts/e2e_acceptance.py
```
Against the real Paystack test environment, replace step 1 with Paystack test keys and complete the hosted checkout
with a Paystack test card; the script's `__control` calls are then performed manually.
