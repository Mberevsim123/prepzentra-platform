# ADR 0001: examination and marketplace boundaries

**Status: Direction approved by the user on 2026-12-21; not implemented.** Approval covers separate examination entitlements and a typed-sale model. Detailed order-line representation, mixed carts, renewal/refund and other policy decisions remain open. The options and implementation constraints are reviewed in [architecture-validation.md](architecture-validation.md); approval is not a release authorisation.

## Context

Existing order items require a marketplace product, and verified payment confirmation invokes download entitlement creation and receipt issuance in one transaction. Download entitlements contain file, watermark and quota semantics. The proposed interactive practice subscription has different access and expiry semantics.

## Proposed direction

Retain the modular monolith and existing verified payment, receipt, audit and outbox infrastructure. Model examination access separately from PDF download entitlements and deterministically dispatch fulfilment according to a validated purchased item type, preserving one atomic verified-settlement transaction and existing marketplace behaviour. Authorise practice server-side from the appropriate active examination entitlement. Keep provider payment status independent from subscription and entitlement state. Avoid recurring billing until separately approved.

## Unresolved decisions

- Whether a subscription is represented by a new typed order line, a compatible product subtype, or another design; how discounts, mixed carts and immutable snapshots work.
- Transaction boundaries, unique keys, lock order, late settlement, renewals, overlaps, refunds and revocation.
- Required privileges, age/privacy policy, content rights, review ownership and question release policy.
- Data migration and rollback of new sales without deleting financial or access history.

## Consequences and approval

This direction reduces accidental coupling between benefits but requires a careful compatibility design and concurrency tests. Alternatives and authoritative research remain outstanding. The user approved the general direction; the detailed financial design and release remain subject to separate decisions and validation.
