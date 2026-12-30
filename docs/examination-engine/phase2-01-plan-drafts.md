# Phase 2: draft examination subscription plans

> **Updated:** The original use of `orders.manage` was too broad because support staff also hold it. Migration `0041` replaces that gate with a dedicated plan permission and adds independent review; see [plan review](phase2-02-plan-review.md). The draft-only and permission descriptions below are historical.

## Decision and scope

The verified Phase 1 catalogue supports selecting an exam and subject without institution data; see [practice scope](practice-scope.md). Phase 2 starts with staff-only draft plans, separate from PDF products and entitlements. Drafts specify a name, integer NGN price in kobo and duration in days. They represent all-examination practice offers in the intended product direction; this increment does not yet persist or enforce an exam scope. No plan is publicly listed or purchasable, and a plan does not grant access.

The existing order and payment flows assume PDF product lines and PDF fulfilment. They cannot safely sell a subscription as a product without typed fulfillment, receipt and refund handling. Paystack's [payment acceptance documentation](https://paystack.com/docs/payments/accept-payments/) says the server must confirm transaction status and amount; its [verification guidance](https://paystack.com/docs/payments/verify-payments/) also warns against delivering value twice. Future payment integration must preserve those checks, reconcile duplicates and remain separate from PDF benefits. Initial subscriptions are prepaid; no automatic recurring billing is enabled.

## API, data and security

`POST /api/v1/admin/exam-subscription-plans` accepts `name`, `price_kobo` and `duration_days` and creates a draft. Name is nonblank, price is a strict integer from 1 to 1,000,000,000 kobo and duration is a strict integer from 1 to 3,650 days. Currency is fixed to NGN. The caller cannot supply currency, creator or status. `GET` on the same path returns a bounded paginated list. Both require `orders.manage` and verified MFA even for normally exempt super-admin sessions. Every creation records an audit event in the same transaction. The existing permission also controls other order operations; a dedicated plan permission may be appropriate if roles must be separated further. There is no update, publish, purchase, access, renewal or refund endpoint in this increment. A correction requires creating another draft. Application APIs do not modify draft fields, but privileged direct database access can bypass that application property.

Migration `0040` adds `exam_subscription_plans` with positive bounded amounts and duration, NGN and DRAFT constraints, user foreign key and timestamps. No legacy order, receipt, payment or PDF entitlement is changed. The table contains only drafts; downgrade deletes every draft in it, so export any needed configuration before rollback. Do not use destructive rollback as a future strategy once paid records exist. Listing uses an exact count and bounded page; large datasets and sorting have not been load-tested.

## Verification

The focused tests passed **3 tests**, and the combined subscription, permission, API-contract, exam-subject and existing marketplace catalogue suite passed **43 tests** on an isolated PostgreSQL database. The fixture recreates the selected database's public schema; never point it at real data. Tests cover draft creation, list, audit rollback, invalid inputs, customer and publisher denial, and MFA enforcement including super-admin. A separate disposable database upgraded through `0040`, passed `alembic check`, downgraded to `0039` and upgraded again. Ruff, the generated OpenAPI and schema documentation, and the documentation link checker passed. The migration rehearsal did not measure production data volume or locks. No production deployment was checked.

## Release and follow-up

Before any plan can be sold, implement and test versioned sellable plan terms and scope, type-aware checkout and immutable snapshots, server-verified settlement, atomic and idempotent entitlement activation, receipt issuance, renewal/expiry, refunds and revocation. Preserve existing PDF flows, test duplicate and late payments, authorization, simultaneous renewals and rollback/rolling-deployment safety. No provider account or real payment was accessed for this increment.
