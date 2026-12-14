"""Financial concurrency tests on real PostgreSQL (plan §20.4). Threads hit the API simultaneously."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.commerce.models import Order
from app.modules.fulfilment.models import Entitlement
from app.modules.payments import service as payments
from app.modules.payments.models import Payment, Refund
from app.modules.receipts.models import Receipt
from tests.db import SessionLocal, run_db
from tests.factories import upload
from tests.finance import catalogue, checkout, fake, key, start_payment
from tests.helpers import API, drain, make_customer, make_staff

pytestmark = pytest.mark.concurrency
N = 8


def _parallel(n: int, fn):
    barrier = threading.Barrier(n)

    def run(i):
        barrier.wait()
        return fn(i)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(run, range(n)))


def _client(app) -> TestClient:
    return TestClient(app, base_url="http://testserver")


def _count(model, *where) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def test_repeated_checkout_same_key_is_one_logical_operation(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    k = key()
    results = _parallel(N, lambda i: _client(client.app).post(API + "/checkout", json={}, headers=c.headers(k)))
    codes = sorted(r.status_code for r in results)
    assert set(codes) <= {201, 409}
    ids = {r.json()["id"] for r in results if r.status_code == 201}
    assert len(ids) == 1
    assert all(r.json()["error"]["code"] == "IDEMPOTENCY_IN_PROGRESS" for r in results if r.status_code == 409)
    assert _count(Order) == 1


def test_concurrent_checkout_different_keys_single_order(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    results = _parallel(N, lambda i: _client(client.app).post(API + "/checkout", json={}, headers=c.headers(key())))
    assert sum(r.status_code == 201 for r in results) == 1
    assert _count(Order) == 1


def test_concurrent_payment_requests_one_active_intention(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    results = _parallel(N, lambda i: _client(client.app).post(API + f"/orders/{order['id']}/payments",
                                                               headers=c.headers(key())))
    assert all(r.status_code in (200, 201, 409) for r in results), [r.text for r in results]
    assert _count(Payment) == 1
    assert fake().initialize_calls == 1
    pids = {r.json()["id"] for r in results if r.status_code in (200, 201)}
    assert len(pids) == 1


def test_concurrent_confirmation_no_duplicate_fulfilment(client):
    (p1, p2) = catalogue(client, 2)
    c = make_customer(client)
    order = checkout(c, [p1, p2])
    payment = start_payment(c, order["id"])
    fake().settle(payment["reference"])
    pid = uuid.UUID(payment["id"])

    def confirm(_):
        return run_db(lambda db: payments.reconcile_payment(db, pid))

    outcomes = _parallel(N, confirm)
    assert set(outcomes) == {"succeeded"}
    assert _count(Entitlement) == 2
    assert _count(Receipt) == 1
    assert _count(Payment, Payment.allocated.is_(True)) == 1


def test_payment_and_first_file_publication_do_not_lose_fulfilment(client):
    owner = make_staff(client, ["super_admin"])
    editor = make_staff(client, ["editor"])
    product = owner.post("/admin/products", {"title": "Pending PDF", "price_kobo": 250_000}).json()
    assert owner.post(f"/admin/products/{product['id']}/publish").status_code == 200
    customer = make_customer(client)
    order = checkout(customer, [product])
    payment = start_payment(customer, order["id"])
    fake().settle(payment["reference"])
    file = upload(editor, product["id"]).json()
    drain()  # editor's upload is scanned but still awaits publication

    def action(index):
        if index == 0:
            return run_db(lambda db: payments.reconcile_payment(db, uuid.UUID(payment["id"])))
        response = _client(client.app).post(API + f"/admin/files/{file['id']}/publish", headers=owner.headers())
        assert response.status_code == 200, response.text
        return "published"

    assert set(_parallel(2, action)) == {"succeeded", "published"}
    drain()
    entitlements = customer.get("/me/entitlements").json()["items"]
    assert len(entitlements) == 1 and entitlements[0]["file_version"] == 1 and entitlements[0]["ready"]


def test_concurrent_refunds_preserve_limit(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    fake().settle(payment["reference"])
    run_db(lambda db: payments.reconcile_payment(db, uuid.UUID(payment["id"])))
    officers = [make_staff(client, ["finance_officer"]) for _ in range(N)]
    results = _parallel(N, lambda i: _client(client.app).post(
        API + f"/payments/{payment['id']}/refunds", json={"amount_kobo": 100_000, "reason": "parallel refund"},
        headers=officers[i].headers(key())))
    accepted = [r for r in results if r.status_code == 201]
    assert len(accepted) == 2  # 2 × ₦1,000 ≤ ₦2,500 < 3 × ₦1,000
    assert all(r.json()["error"]["code"] == "REFUND_LIMIT_EXCEEDED" for r in results if r.status_code == 409)
    with SessionLocal() as db:
        total = db.scalar(select(func.sum(Refund.amount_kobo)))
    assert total <= 250_000


def test_concurrent_approvals_single_provider_refund(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    fake().settle(payment["reference"])
    run_db(lambda db: payments.reconcile_payment(db, uuid.UUID(payment["id"])))
    maker = make_staff(client, ["finance_officer"])
    refund = maker.post(f"/payments/{payment['id']}/refunds", {"reason": "parallel approvals"}, idem=key()).json()
    checkers = [make_staff(client, ["finance_officer"]) for _ in range(N)]
    results = _parallel(N, lambda i: _client(client.app).post(
        API + "/admin/refunds", json={"refund_id": refund["id"], "decision": "APPROVE"}, headers=checkers[i].headers(key())))
    assert sum(r.status_code == 200 for r in results) == 1
    assert len(fake().refunds) == 1


def test_concurrent_discount_redemption_respects_cap(client):
    (p,) = catalogue(client)
    fin = make_staff(client, ["finance_officer"])
    fin.post("/admin/discounts", {"code": "ONLYONE", "kind": "FIXED", "value": 10_000, "max_redemptions": 1,
                                  "per_user_limit": 1})
    customers = [make_customer(client) for _ in range(N)]
    for cu in customers:
        cu.post("/cart/items", {"product_id": p["id"]})
        assert cu.put("/cart/discount", {"code": "ONLYONE"}).status_code == 200
    results = _parallel(N, lambda i: _client(client.app).post(API + "/checkout", json={}, headers=customers[i].headers(key())))
    with SessionLocal() as db:
        discounted = db.scalar(select(func.count()).select_from(Order).where(Order.discount_kobo > 0))
    assert discounted == 1
    assert sum(r.status_code == 201 for r in results) == 1
