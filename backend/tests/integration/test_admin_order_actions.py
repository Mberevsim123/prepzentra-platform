"""Admin order actions: complete a pending order (Paystack first, then an offline payment recorded by the owner),
grant the order's materials at no charge, and revoke them again."""

from __future__ import annotations

from tests.finance import catalogue, checkout, fake, key, start_payment
from tests.helpers import make_customer, make_staff


def _library(customer) -> set[str]:
    return {e["product_id"] for e in customer.get("/me/entitlements").json()["items"] if e["status"] == "ACTIVE"}


def test_complete_verifies_with_paystack_first(client):
    owner = make_staff(client, ["super_admin"])
    customer = make_customer(client)
    [product] = catalogue(client)
    order = checkout(customer, [product])
    payment = start_payment(customer, order["id"])
    fake().settle(payment["reference"])  # customer paid, but the webhook never arrived

    r = owner.post(f"/admin/orders/{order['id']}/complete", {})
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "verified" and r.json()["order"]["status"] == "PAID"
    assert product["id"] in _library(customer)


def test_offline_payment_only_by_owner_with_a_note(client):
    owner, finance = make_staff(client, ["super_admin"]), make_staff(client, ["finance_officer"])
    customer = make_customer(client)
    [product] = catalogue(client)
    order = checkout(customer, [product])

    r = finance.post(f"/admin/orders/{order['id']}/complete", {})
    assert r.status_code == 200 and r.json()["outcome"] == "not_paid"  # Paystack has nothing: nothing changes
    assert finance.post(f"/admin/orders/{order['id']}/complete", {"manual": True, "note": "bank transfer"}).status_code == 403
    assert owner.post(f"/admin/orders/{order['id']}/complete", {"manual": True}).status_code == 422  # note required

    r = owner.post(f"/admin/orders/{order['id']}/complete", {"manual": True, "note": "GTBank transfer 12 Dec, ref 4471"})
    assert r.status_code == 200, r.text
    assert r.json()["outcome"] == "manual" and r.json()["order"]["status"] == "PAID"
    assert product["id"] in _library(customer)
    assert customer.get("/me/receipts").json()["items"], "a receipt is issued"
    # paid orders can't be completed twice
    assert owner.post(f"/admin/orders/{order['id']}/complete", {"manual": True, "note": "again please"}).status_code == 409
    # an offline payment is never refunded through Paystack
    payment = [p for p in owner.get(f"/admin/orders/{order['id']}").json()["payments"] if p["status"] == "SUCCEEDED"][0]
    r = owner.post(f"/payments/{payment['id']}/refunds", {"reason": "customer changed mind", "revoke_access": True}, idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "OFFLINE_PAYMENT"


def test_grant_and_revoke_access(client):
    owner = make_staff(client, ["super_admin"])
    customer = make_customer(client)
    [product] = catalogue(client)
    order = checkout(customer, [product])

    r = owner.post(f"/admin/orders/{order['id']}/grant-access", {"note": "goodwill after failed card"})
    assert r.status_code == 200, r.text
    assert r.json()["order"]["status"] == "PENDING_PAYMENT"  # access given, order not marked paid
    assert product["id"] in _library(customer)

    r = owner.post(f"/admin/orders/{order['id']}/revoke-access", {"note": "granted by mistake"})
    assert r.status_code == 200 and r.json()["revoked"] == 1
    assert product["id"] not in _library(customer)

    owner.post(f"/admin/orders/{order['id']}/grant-access", {"note": "restored"})
    assert product["id"] in _library(customer)
