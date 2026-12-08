"""Financial flow helpers for Sprint 3+ tests."""

from __future__ import annotations

import uuid

from app.integrations.payment.provider import FakePaystack, get_payment_provider
from tests.factories import publish_product
from tests.helpers import API, ApiUser, drain, make_staff


def key() -> str:
    return str(uuid.uuid4())


def fake() -> FakePaystack:
    p = get_payment_provider()
    assert isinstance(p, FakePaystack)
    return p


def catalogue(client, n: int = 1, prices: list[int] | None = None) -> list[dict]:
    editor = make_staff(client, ["editor"])
    publisher = make_staff(client, ["publisher"])
    prices = prices or [250_000] * n
    return [publish_product(editor, publisher, price_kobo=p) for p in prices]


def checkout(customer: ApiUser, products: list[dict]) -> dict:
    for p in products:
        r = customer.post("/cart/items", {"product_id": p["id"]})
        assert r.status_code == 201, r.text
    r = customer.post("/checkout", {}, idem=key())
    assert r.status_code == 201, r.text
    return r.json()


def start_payment(customer: ApiUser, order_id: str) -> dict:
    r = customer.post(f"/orders/{order_id}/payments", idem=key())
    assert r.status_code == 201, r.text
    return r.json()


def send_webhook(client, body: bytes, signature: str):
    return client.post(API + "/webhooks/paystack", content=body,
                       headers={"x-paystack-signature": signature, "Content-Type": "application/json"})


def pay(client, customer: ApiUser, products: list[dict]) -> tuple[dict, dict]:
    """Checkout → initialise → customer pays → signed webhook → worker verification."""
    order = checkout(customer, products)
    payment = start_payment(customer, order["id"])
    body, sig = fake().settle(payment["reference"])
    assert send_webhook(client, body, sig).status_code == 200
    drain()
    return order, payment
