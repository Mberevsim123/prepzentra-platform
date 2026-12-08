"""Financial abuse, injection, session and miscellaneous hardening checks (plan §15.9, §20.6)."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import settings
from app.integrations.storage.provider import LocalStorage, StorageError
from tests.finance import catalogue, key, pay
from tests.helpers import API, PASSWORD, create_user, login, make_customer, make_staff


def test_negative_and_malformed_financial_inputs(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    _, payment = pay(client, c, [p])
    fin = make_staff(client, ["finance_officer"])
    for amount in (-1, 0, "1000", 1.5):
        r = fin.post(f"/payments/{payment['id']}/refunds", {"amount_kobo": amount, "reason": "abuse test"}, idem=key())
        assert r.status_code == 422, amount
    editor = make_staff(client, ["editor"])
    assert editor.post("/admin/products", {"title": "Neg", "price_kobo": -500}).status_code == 422
    assert editor.post("/admin/products", {"title": "Float", "price_kobo": 99.99}).status_code == 422


def test_idempotency_keys_are_scoped_per_actor(client):
    (p,) = catalogue(client)
    shared = key()
    a, b = make_customer(client), make_customer(client)
    for cust in (a, b):
        cust.post("/cart/items", {"product_id": p["id"]})
        assert cust.post("/checkout", {}, idem=shared).status_code == 201
    assert a.get("/me/orders").json()["items"][0]["id"] != b.get("/me/orders").json()["items"][0]["id"]


@pytest.mark.parametrize("q", ["' OR 1=1 --", "\\'; DROP TABLE users; --", "<script>alert(1)</script>", "%%%%", "a & b | !c"])
def test_injection_payloads_in_search(client, q):
    r = client.get(API + "/search", params={"q": q})
    assert r.status_code == 200
    r = client.get(API + "/products", params={"q": q})
    assert r.status_code == 200
    r = client.get(API + "/jobs", params={"q": q})
    assert r.status_code == 200


def test_session_rotation_on_login(client):
    email = "rotate@example.com"
    create_user(email)
    t1 = login(client, email)["access_token"]
    t2 = login(client, email)["access_token"]
    assert t1 != t2


def test_bogus_tokens_rejected(client):
    for token in ("", "x", "a" * 500, "' OR '1'='1"):
        r = client.get(API + "/me", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401


def test_webhook_oversize_rejected(client):
    r = client.post(API + "/webhooks/paystack", content=b"{" + b" " * (settings.MAX_WEBHOOK_BYTES + 10) + b"}",
                    headers={"x-paystack-signature": "x", "Content-Type": "application/json"})
    assert r.status_code == 413


def test_storage_key_traversal_blocked(tmp_path):
    s = LocalStorage(str(tmp_path))
    for bad in ("../etc/passwd", "/abs/path", "a/../../b", "x" * 600, ""):
        with pytest.raises(StorageError):
            s.put(bad, b"x")


def test_pagination_caps(client):
    assert client.get(API + "/products", params={"page_size": 101}).status_code == 422
    assert client.get(API + "/products", params={"page": 0}).status_code == 422


def test_password_not_echoed_or_logged(client, caplog):
    r = client.post(API + "/auth/login", json={"email": "nobody@example.com", "password": "Sup3r-Secret-Value!"})
    assert "Sup3r-Secret-Value!" not in r.text
    assert "Sup3r-Secret-Value!" not in caplog.text


def test_unverified_user_cannot_pay_or_download(client):
    (p,) = catalogue(client)
    c = make_customer(client, verified=False)
    c.post("/cart/items", {"product_id": p["id"]})
    assert c.post("/checkout", {}, idem=key()).status_code == 403
    assert c.post(f"/entitlements/{uuid.uuid4()}/grants").status_code == 403


def test_cors_rejects_unknown_origin(client):
    r = client.options(API + "/auth/login", headers={"Origin": "https://evil.example",
                                                     "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in r.headers
    r = client.options(API + "/auth/login", headers={"Origin": "http://localhost:3000",
                                                     "Access-Control-Request-Method": "POST"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_data_export_and_deletion_request(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    data = c.get("/me/data-export").json()
    assert data["profile"]["email"] == c.email and len(data["orders"]) == 1 and len(data["receipts"]) == 1
    assert "password_hash" not in str(data)
    assert c.post("/me/deletion-request", {"confirm": False}).status_code == 400
    assert c.post("/me/deletion-request", {"confirm": True, "reason": "closing account"}).status_code == 202


def test_password_reset_does_not_leak_account_existence_timing_shape(client):
    create_user("exists@example.com", password=PASSWORD)
    a = client.post(API + "/auth/password/reset-request", json={"email": "exists@example.com"})
    b = client.post(API + "/auth/password/reset-request", json={"email": "ghost@example.com"})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
