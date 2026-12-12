"""Regression tests for the security / data-integrity hardening pass (migration 0004)."""

from __future__ import annotations

import json
import struct
import uuid
import zlib
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.core.security import DecryptionError, decrypt_field, encrypt_field
from app.core.time import utcnow
from app.modules.identity.models import User
from app.modules.notifications.models import Notification
from app.modules.payments.models import FinancialIdempotency, WebhookEvent
from app.modules.payments.service import minimise_webhook
from tests.db import SessionLocal, run, run_db
from tests.factories import publish_product
from tests.finance import checkout, fake, key, send_webhook, start_payment
from tests.helpers import API, PASSWORD, drain, make_customer, make_staff


def _raw(sql: str, **params):
    with SessionLocal() as db:
        return db.execute(text(sql), params).scalar()


def _png() -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + \
        chunk(b"IEND", b"")


# ------------------------------------------------------------------------------- user region / state of origin
def test_register_with_region_and_state_is_encrypted_at_rest(client):
    r = client.post(API + "/auth/register", json={
        "email": "zone@example.com", "password": PASSWORD, "accept_terms": True, "phone": "+2348012345678",
        "region": "SOUTH_SOUTH", "state_of_origin": "AKWA_IBOM"})
    assert r.status_code == 201, r.text
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "zone@example.com"))
        assert (u.region, u.state_of_origin, u.phone) == ("SOUTH_SOUTH", "AKWA_IBOM", "+2348012345678")
    raw_state = _raw("SELECT state_of_origin FROM users WHERE email = 'zone@example.com'")
    raw_phone = _raw("SELECT phone FROM users WHERE email = 'zone@example.com'")
    assert raw_state.startswith("enc:") and "AKWA" not in raw_state
    assert raw_phone.startswith("enc:") and "234801" not in raw_phone
    # region is deliberately plaintext (aggregate reporting) but constrained to the six zones
    assert _raw("SELECT region FROM users WHERE email = 'zone@example.com'") == "SOUTH_SOUTH"


def test_region_and_state_are_validated(client):
    base = {"email": "bad@example.com", "password": PASSWORD, "accept_terms": True}
    assert client.post(API + "/auth/register", json={**base, "region": "ATLANTIS"}).status_code == 422
    assert client.post(API + "/auth/register", json={**base, "state_of_origin": "Lagos'; --"}).status_code == 422
    make_customer(client)  # a row for the CHECK to reject
    with SessionLocal() as db, pytest.raises(IntegrityError):  # DB CHECK is the last line of defence
        db.execute(update(User).values(region="NOWHERE"))
        db.flush()


def test_profile_update_region_and_state(client):
    c = make_customer(client)
    r = c.patch("/me", {"region": "NORTH_CENTRAL", "state_of_origin": "FCT"})
    assert r.status_code == 200, r.text
    assert (r.json()["region"], r.json()["state_of_origin"]) == ("NORTH_CENTRAL", "FCT")
    assert c.get("/me").json()["state_of_origin"] == "FCT"


# ------------------------------------------------------------------------------- field encryption
def test_ciphertext_is_bound_to_its_column():
    token = encrypt_field("+2348012345678", "users.phone")
    assert decrypt_field(token, "users.phone") == "+2348012345678"
    with pytest.raises(DecryptionError):  # copying a ciphertext into another column must not decrypt
        decrypt_field(token, "users.state_of_origin")
    assert encrypt_field("same", "users.phone") != encrypt_field("same", "users.phone")  # random nonce


def test_notification_recipient_is_encrypted_at_rest(client, mail):
    client.post(API + "/auth/register", json={"email": "notify@example.com", "password": PASSWORD,
                                              "accept_terms": True})
    drain()
    assert any(m.to == "notify@example.com" for m in mail.outbox)
    raw = _raw("SELECT recipient FROM notifications LIMIT 1")
    assert raw.startswith("enc:") and "notify@" not in raw
    with SessionLocal() as db:
        assert db.scalar(select(Notification.recipient)) == "notify@example.com"


# ------------------------------------------------------------------------------- product image
def test_product_image_upload_serve_and_reject_svg(client):
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    product = publish_product(editor, publisher)
    png = _png()
    r = publisher.client.put(API + f"/admin/products/{product['id']}/image", headers=publisher.headers(),
                             files={"file": ("cover.png", png, "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["content_type"] == "image/png" and r.json()["size"] == len(png)
    img = client.get(API + f"/products/{product['slug']}/image")
    assert img.status_code == 200 and img.content == png
    assert img.headers["content-type"] == "image/png" and img.headers["x-content-type-options"] == "nosniff"
    listed = client.get(API + "/products").json()["items"]
    assert any(p["slug"] == product["slug"] and p["image_url"] for p in listed)
    # SVG (scriptable) and spoofed content types are rejected by magic-byte sniffing
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    r = publisher.client.put(API + f"/admin/products/{product['id']}/image", headers=publisher.headers(),
                             files={"file": ("x.png", svg, "image/png")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


# ------------------------------------------------------------------------------- payments
def test_webhook_payload_is_minimised():
    payload = {"event": "charge.success", "data": {
        "id": 1, "reference": "PZP-1", "status": "success", "amount": 100, "currency": "NGN",
        "customer": {"email": "victim@example.com", "phone": "+234"}, "authorization": {"last4": "4081", "bin": "408408"},
        "ip_address": "1.2.3.4"}}
    kept = minimise_webhook(payload)
    assert kept == {"event": "charge.success", "data": {"id": 1, "reference": "PZP-1", "status": "success",
                                                         "amount": 100, "currency": "NGN"}}


def test_stored_webhook_has_no_customer_pii(client):
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    customer = make_customer(client)
    order = checkout(customer, [publish_product(editor, publisher)])
    payment = start_payment(customer, order["id"])
    body, sig = fake().settle(payment["reference"])
    assert "customer" in json.loads(body)["data"]
    assert send_webhook(client, body, sig).status_code == 200
    with SessionLocal() as db:
        ev = db.scalar(select(WebhookEvent))
        assert "customer" not in ev.payload["data"] and customer.email not in json.dumps(ev.payload)


def test_malformed_webhook_is_rejected_not_500(client):
    body = b'{"event": "charge.success", "data": "not-an-object"}'
    r = send_webhook(client, body, fake().sign(body))
    assert r.status_code == 422


def test_refund_maker_checker_enforced_by_database(client):
    from tests.finance import pay

    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    customer = make_customer(client)
    _, payment = pay(client, customer, [publish_product(editor, publisher, price_kobo=5_000_000)])
    finance = make_staff(client, ["finance_officer"])
    finance.step_up()
    r = finance.post(f"/payments/{payment['id']}/refunds", {"reason": "duplicate purchase"}, idem=key())
    assert r.status_code == 201, r.text
    with SessionLocal() as db, pytest.raises(IntegrityError):  # self-approval without auto flag violates CHECK
        db.execute(text("UPDATE refunds SET approved_by = requested_by, status = 'PROCESSING'"))
        db.flush()


def _respond(status: int, body: dict):
    async def fn():
        return status, body

    return fn


def test_stale_idempotency_claim_is_taken_over(client):
    from app.modules.payments.idempotency import canonical_hash, run_idempotent

    actor, k = uuid.uuid4(), str(uuid.uuid4())
    from app.modules.identity import service as identity

    actor = run_db(lambda db: identity.create_user_with_roles(db, email=f"{k[:8]}@example.com", password=PASSWORD,
                                                              roles=[], verified=True)).id  # actor FK must exist
    with SessionLocal() as db:
        h = canonical_hash("op", {}, None)
        db.add(FinancialIdempotency(actor_id=actor, operation="op", key=k, request_hash=h, state="IN_PROGRESS",
                                    created_at=utcnow(), updated_at=utcnow(), expires_at=utcnow() + timedelta(days=1)))
        db.commit()
    from app.core.exceptions import Conflict

    with pytest.raises(Conflict):  # a fresh in-progress claim still blocks duplicates
        run(run_idempotent(actor_id=actor, operation="op", key=k, params={}, body=None, fn=_respond(200, {})))
    with SessionLocal() as db:
        db.execute(update(FinancialIdempotency).values(updated_at=utcnow() - timedelta(minutes=11)))
        db.commit()
    r = run(run_idempotent(actor_id=actor, operation="op", key=k, params={}, body=None, fn=_respond(201, {"id": "x"})))
    assert r.status_code == 201


# ------------------------------------------------------------------------------- support / privacy
def test_support_request_cannot_reference_another_users_order(client):
    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    victim, attacker = make_customer(client), make_customer(client)
    order = checkout(victim, [publish_product(editor, publisher)])
    body = {"category": "payment", "subject": "Refund me", "message": "Please refund this order now.",
            "order_id": order["id"]}
    assert attacker.post("/support/requests", body).status_code == 404
    r = victim.post("/support/requests", body)
    assert r.status_code == 201, r.text
    raw = _raw("SELECT message FROM support_requests LIMIT 1")
    assert raw.startswith("enc:") and "refund" not in raw.lower()


def test_data_export_includes_region_and_state(client):
    c = make_customer(client)
    c.patch("/me", {"region": "SOUTH_WEST", "state_of_origin": "OYO"})
    r = c.get("/me/data-export")
    assert r.status_code == 200, r.text
    profile = r.json()["profile"]
    assert (profile["region"], profile["state_of_origin"]) == ("SOUTH_WEST", "OYO")


def test_product_image_resized_webp_variants_are_cached(client):
    import io

    from PIL import Image

    editor, publisher = make_staff(client, ["editor"]), make_staff(client, ["publisher"])
    product = publish_product(editor, publisher)
    buf = io.BytesIO()
    Image.new("RGB", (1000, 1400), (20, 60, 120)).save(buf, "PNG")
    r = publisher.client.put(API + f"/admin/products/{product['id']}/image", headers=publisher.headers(),
                             files={"file": ("cover.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    url = next(p["image_url"] for p in client.get(API + "/products").json()["items"] if p["slug"] == product["slug"])
    assert "?v=" in url  # versioned, so it can be cached for a year
    img = client.get(API + f"/products/{product['slug']}/image?w=480&v=abc")
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp"
    assert "immutable" in img.headers["cache-control"]
    with Image.open(io.BytesIO(img.content)) as im:
        assert im.size == (480, 672)
    # served again from the stored variant, and revalidation answers 304 without a body
    again = client.get(API + f"/products/{product['slug']}/image?w=480&v=abc",
                       headers={"If-None-Match": img.headers["etag"]})
    assert again.status_code == 304 and not again.content
    # only the fixed display sizes are generated
    assert client.get(API + f"/products/{product['slug']}/image?w=123").status_code == 400
