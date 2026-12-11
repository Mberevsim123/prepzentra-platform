"""Failure injection (plan §20.5): the system must recover safely and reconcile."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

import redis.asyncio
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from app.core.redis import set_redis
from app.core.time import utcnow
from app.events.models import OutboxEvent
from app.events.outbox import dispatch_batch
from app.modules.commerce.models import Order
from app.modules.fulfilment.models import Entitlement
from app.modules.payments import service as payments
from app.modules.payments.models import Payment
from app.modules.receipts.models import Receipt
from tests.db import SessionLocal, emit_event, run, run_db
from tests.finance import catalogue, checkout, fake, key, send_webhook, start_payment
from tests.helpers import API, PASSWORD, create_user, drain, make_customer


def _requeue():
    with SessionLocal() as db:
        db.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE status = 'PENDING'"))
        db.commit()


def test_external_success_then_timeout_is_reconciled(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    body, sig = fake().settle(payment["reference"])
    fake().timeout_next_verify = 1  # provider settled, but our verification call times out
    send_webhook(client, body, sig)
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PENDING_PAYMENT"
    with SessionLocal() as db:
        db.execute(text("UPDATE payments SET updated_at = now() - interval '1 hour'"))
        db.commit()
    run_db(payments.run_reconciliation)
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"


def test_crash_before_commit_leaves_no_partial_state(client, monkeypatch):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    body, sig = fake().settle(payment["reference"])
    from app.modules.receipts import service as receipts

    original = receipts.issue_receipt
    calls = {"n": 0}

    async def crash(*a, **k):
        calls["n"] += 1
        raise RuntimeError("simulated process crash")

    monkeypatch.setattr(receipts, "issue_receipt", crash)
    send_webhook(client, body, sig)
    drain()
    assert calls["n"] == 1
    with SessionLocal() as db:
        assert db.scalar(select(Order.status)) == "PENDING_PAYMENT"
        assert db.scalar(select(Payment.status)) == "PENDING"
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 0
        assert db.scalar(select(func.count()).select_from(Receipt)) == 0
    monkeypatch.setattr(receipts, "issue_receipt", original)
    _requeue()
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"


def test_out_of_order_refund_event_before_local_refund(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    body = json.dumps({"event": "refund.processed", "data": {"id": 777, "status": "processed", "amount": 1000,
                                                             "transaction_reference": payment["reference"]}}).encode()
    send_webhook(client, body, fake().sign(body))
    body2, sig2 = fake().settle(payment["reference"])
    send_webhook(client, body2, sig2)
    drain()
    with SessionLocal() as db:
        statuses = dict(db.execute(text("SELECT event_type, status FROM webhook_events")).all())
    assert statuses == {"refund.processed": "IGNORED", "charge.success": "PROCESSED"}
    assert c.get(f"/payments/{payment['id']}").json()["status"] == "SUCCEEDED"


def test_worker_restart_during_processing(client):
    c = make_customer(client)
    emit_event("user.security_alert", {"user_id": str(c.user_id), "reason": "account_locked"})
    with SessionLocal() as db:
        # a worker claimed the event and died
        db.execute(text("UPDATE outbox_events SET status='PROCESSING', locked_until = now() + interval '5 minutes'"))
        db.commit()
    assert run(dispatch_batch()) == 0  # still locked by the dead worker
    with SessionLocal() as db:
        db.execute(text("UPDATE outbox_events SET locked_until = now() - interval '1 second'"))
        db.commit()
    assert run(dispatch_batch()) == 1
    with SessionLocal() as db:
        assert db.scalar(select(OutboxEvent.status)) == "DONE"


def test_database_interruption_returns_503(client, monkeypatch):
    from app.modules.operations import service as ops

    async def broken(*a, **k):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    async def not_ready(db):
        return {"status": "not_ready", "checks": {"database": "unavailable", "redis": "ok"}}

    monkeypatch.setattr(ops, "readiness", not_ready)
    assert client.get("/health/ready").status_code == 503
    from app.modules.catalogue import service as catalogue_service

    monkeypatch.setattr(catalogue_service, "category_descendants", broken)
    c2 = client.__class__(client.app, raise_server_exceptions=False)
    r = c2.get(API + "/products", params={"category": "anything"})
    assert r.status_code in (200, 503)
    from app.modules.identity import service as identity

    monkeypatch.setattr(identity, "request_password_reset", broken)
    r = c2.post(API + "/auth/password/reset-request", json={"email": "a@example.com"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
    assert "connection refused" not in r.text


def test_redis_outage_fails_open_for_rate_limits_and_reports_not_ready(client):
    create_user("redis@example.com")
    set_redis(redis.asyncio.Redis(host="127.0.0.1", port=1, socket_timeout=0.2, socket_connect_timeout=0.2))
    r = client.post(API + "/auth/login", json={"email": "redis@example.com", "password": PASSWORD, "client": "api"})
    assert r.status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 503 and ready.json()["checks"]["redis"] == "unavailable"


def test_storage_outage_does_not_lose_fulfilment(client):
    from app.integrations.storage.provider import get_storage

    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    body, sig = fake().settle(payment["reference"])
    get_storage().fail_writes = True
    send_webhook(client, body, sig)
    drain()
    get_storage().fail_writes = False
    ent = c.get("/me/entitlements").json()["items"][0]
    assert ent["ready"] is False
    assert c.post(f"/entitlements/{ent['id']}/grants").json()["error"]["code"] == "FILE_PREPARING"
    _requeue()
    drain()
    assert c.get("/me/entitlements").json()["items"][0]["ready"] is True


def test_stale_initialising_payment_recovered(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    # process crashed after persisting the reference but before calling the provider
    with SessionLocal() as db:
        db.add(Payment(order_id=uuid.UUID(order["id"]), user_id=c.user_id, provider="paystack",
                       reference="PZP-CRASHED-0001", short_ref="10000001", amount_kobo=250_000, currency="NGN", status="INITIALISING",
                       created_at=utcnow() - timedelta(hours=1), updated_at=utcnow() - timedelta(hours=1)))
        db.commit()
    r = c.post(f"/orders/{order['id']}/payments", idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "PAYMENT_IN_PROGRESS"
    run_db(payments.run_reconciliation)
    with SessionLocal() as db:
        assert db.scalar(select(Payment.status).where(Payment.reference == "PZP-CRASHED-0001")) == "FAILED"
    assert c.post(f"/orders/{order['id']}/payments", idem=key()).status_code == 201
