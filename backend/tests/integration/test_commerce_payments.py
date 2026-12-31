from __future__ import annotations

import re
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, select, text

from app.core.exceptions import Conflict
from app.core.time import utcnow
from app.integrations.payment.provider import TransactionInfo
from app.modules.commerce.models import Order
from app.modules.fulfilment.models import Entitlement
from app.modules.payments import service as payments
from app.modules.payments.models import Payment, ReconciliationCase, WebhookEvent
from app.modules.receipts.models import Receipt
from tests.db import SessionLocal, run_db
from tests.finance import catalogue, checkout, fake, key, pay, send_webhook, start_payment
from tests.helpers import API, drain, make_customer, make_staff


def test_cart_server_side_pricing(client):
    p1, p2 = catalogue(client, prices=[250_000, 150_000])
    c = make_customer(client)
    assert c.post("/cart/items", {"product_id": p1["id"], "price_kobo": 1}).status_code == 422  # client price rejected
    c.post("/cart/items", {"product_id": p1["id"]})
    c.post("/cart/items", {"product_id": p1["id"]})  # duplicate add is idempotent
    cart = c.post("/cart/items", {"product_id": p2["id"]}).json()
    assert len(cart["items"]) == 2 and cart["total_kobo"] == 400_000
    item = cart["items"][1]["id"]
    cart = c.patch(f"/cart/items/{item}", {"saved_for_later": True}).json()
    assert cart["total_kobo"] == 250_000
    other = make_customer(client)
    assert other.delete(f"/cart/items/{item}").status_code == 404  # cannot touch another user's cart


def test_checkout_creates_immutable_snapshot(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    assert order["status"] == "PENDING_PAYMENT" and order["total_kobo"] == 250_000
    assert order["items"][0]["product_title_snapshot"] == p["title"]
    pub = make_staff(client, ["publisher"])
    pub.patch(f"/admin/products/{p['id']}", {"price_kobo": 999_000, "title": "Renamed"})
    again = c.get(f"/orders/{order['id']}").json()
    assert again["items"][0]["unit_price_kobo"] == 250_000 and again["items"][0]["product_title_snapshot"] == p["title"]
    assert c.get("/cart").json()["items"] == []  # cart consumed


def test_checkout_requires_verified_account_and_key(client):
    (p,) = catalogue(client)
    unverified = make_customer(client, verified=False)
    unverified.post("/cart/items", {"product_id": p["id"]})
    r = unverified.post("/checkout", {}, idem=key())
    assert r.status_code == 403 and r.json()["error"]["code"] == "ACCOUNT_NOT_VERIFIED"
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    assert c.post("/checkout", {}).json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert c.post("/checkout", {}, idem="not-a-uuid").status_code == 400
    assert c.post("/checkout", {}, idem="6f1c0e1e-4a3b-11ee-be56-0242ac120002").status_code == 400  # uuid1 rejected


def test_checkout_price_changed_guard(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    r = c.post("/checkout", {"expected_total_kobo": 1}, idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRICE_CHANGED"


def test_end_to_end_payment_fulfilment_and_receipt(client, mail):
    p1, p2 = catalogue(client, 2)
    c = make_customer(client)
    order, payment = pay(client, c, [p1, p2])
    assert re.fullmatch(r"PZ[A-HJ-NP-Z2-9]{6}", order["order_reference"])  # 8 characters, starts with PZ
    assert re.fullmatch(r"[1-9]\d{7}", payment["short_ref"]) and payment["reference"] == payment["short_ref"]
    assert payment["status"] == "PENDING" and payment["authorization_url"].startswith("https://")
    o = c.get(f"/orders/{order['id']}").json()
    assert o["status"] == "PAID" and o["paid_at"]
    pay_now = c.get(f"/payments/{payment['id']}").json()
    assert pay_now["status"] == "SUCCEEDED" and pay_now["verified_at"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 2
        r = db.scalar(select(Receipt))
        assert re.fullmatch(r"\d{8}", r.receipt_number) and r.short_number == r.receipt_number and r.receipt_snapshot["total_paid_kobo"] == 500_000
        assert "card" not in str(r.receipt_snapshot).lower() or r.receipt_snapshot["payment_channel"] == "card"
    receipts = c.get("/me/receipts").json()
    assert receipts["total"] == 1
    subjects = [m.subject for m in mail.outbox]
    assert any("Payment confirmed" in s for s in subjects)
    # already owned products cannot be bought again
    assert c.post("/cart/items", {"product_id": p1["id"]}).json()["error"]["code"] == "ALREADY_OWNED"


def test_one_active_payment_intention(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    first = start_payment(c, order["id"])
    r = c.post(f"/orders/{order['id']}/payments", idem=key())  # different key, same order
    assert r.status_code == 200 and r.json()["id"] == first["id"]
    assert fake().initialize_calls == 1


@pytest.mark.parametrize("status", ["pending", "failed", "reversed", "abandoned"])
def test_confirmation_rejects_non_successful_provider_status(client, status):
    (product,) = catalogue(client)
    customer = make_customer(client)
    order = checkout(customer, [product])
    payment = start_payment(customer, order["id"])
    info = TransactionInfo(
        reference=payment["reference"], status=status, amount_kobo=order["total_kobo"],
        currency="NGN", provider_id="synthetic",
    )
    with pytest.raises(Conflict, match="Only successful payments"):
        run_db(lambda db: payments.confirm_payment(db, UUID(payment["id"]), info))
    with SessionLocal() as db:
        saved = db.get(Payment, UUID(payment["id"]))
        assert saved.status == "PENDING" and not saved.allocated
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 0
        assert db.scalar(select(func.count()).select_from(Receipt)) == 0


def test_idempotent_replay_and_key_reuse(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    c.post("/cart/items", {"product_id": p["id"]})
    k = key()
    a = c.post("/checkout", {}, idem=k)
    b = c.post("/checkout", {}, idem=k)
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    assert b.headers.get("idempotent-replayed") == "true"
    r = c.post("/checkout", {"expected_total_kobo": 5}, idem=k)
    assert r.status_code == 409 and r.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Order)) == 1


def test_webhook_signature_and_duplicates(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    body, sig = fake().settle(payment["reference"])
    assert send_webhook(client, body, "deadbeef").status_code == 403
    assert send_webhook(client, body, "").status_code == 403
    assert send_webhook(client, body, sig).json()["status"] == "accepted"
    assert send_webhook(client, body, sig).json()["status"] == "duplicate"
    drain()
    drain()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 1
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 1
        assert db.scalar(select(func.count()).select_from(Receipt)) == 1


def test_forged_callback_does_not_confirm(client):
    """A browser callback or a webhook whose provider record disagrees never confirms payment."""
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    # attacker hits the callback URL / sends a validly-signed but premature event: provider still says pending
    import json

    body = json.dumps({"event": "charge.success", "data": {"id": 1, "reference": payment["reference"],
                                                           "status": "success", "amount": 250000, "currency": "NGN"}}).encode()
    send_webhook(client, body, fake().sign(body))
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PENDING_PAYMENT"
    client.get(f"http://testserver/checkout/complete?reference={payment['reference']}")
    assert c.get(f"/payments/{payment['id']}?refresh=true").json()["status"] == "PENDING"


def test_incorrect_amount_and_currency_rejected(client):
    (p,) = catalogue(client)
    for kwargs, kind in (({"amount_kobo": 100}, "AMOUNT_MISMATCH"), ({"currency": "USD"}, "CURRENCY_MISMATCH")):
        c = make_customer(client)
        order = checkout(c, [p])
        payment = start_payment(c, order["id"])
        body, sig = fake().settle(payment["reference"], **kwargs)
        send_webhook(client, body, sig)
        drain()
        assert c.get(f"/orders/{order['id']}").json()["status"] == "PENDING_PAYMENT"
        with SessionLocal() as db:
            assert db.scalar(select(ReconciliationCase).where(ReconciliationCase.kind == kind)) is not None


def test_timeout_marks_unknown_and_reconciles_without_double_charge(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    fake().timeout_next_initialize = 1
    r = c.post(f"/orders/{order['id']}/payments", idem=key())
    assert r.status_code == 202 and r.json()["status"] == "UNKNOWN"
    pid = r.json()["id"]
    # retry must reconcile with the provider first — never charge blindly after a timeout
    fake().timeout_next_verify = 1
    r = c.post(f"/payments/{pid}/retry", idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "PAYMENT_IN_PROGRESS"
    assert fake().initialize_calls == 1
    # provider reachable: the unpaid, never-delivered attempt is superseded by a fresh one
    r = c.post(f"/payments/{pid}/retry", idem=key())
    assert r.status_code == 201 and r.json()["id"] != pid and r.json()["attempt_number"] == 2
    assert c.get(f"/payments/{pid}").json()["status"] == "FAILED"
    body, sig = fake().settle(r.json()["reference"])
    send_webhook(client, body, sig)
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"


def test_provider_rejection_then_retry(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    fake().fail_next_initialize = 1
    r = c.post(f"/orders/{order['id']}/payments", idem=key())
    assert r.status_code == 502
    pid = r.json()["error"]["details"]["payment_id"]
    r = c.post(f"/payments/{pid}/retry", idem=key())
    assert r.status_code == 201 and r.json()["attempt_number"] == 2


def test_missed_webhook_recovered_by_reconciliation(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    fake().settle(payment["reference"])  # customer paid, webhook never arrives
    stats = run_db(payments.run_reconciliation)
    assert stats["succeeded"] == 1
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"


def test_duplicate_external_settlement_escalated(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    first = start_payment(c, order["id"])
    # simulate an attempt that was marked failed locally but the customer still paid it
    with SessionLocal() as db:
        pay1 = db.get(Payment, __import__("uuid").UUID(first["id"]))
        pay1.status = "FAILED"
        db.commit()
    second = c.post(f"/payments/{first['id']}/retry", idem=key()).json()
    for ref in (second["reference"], first["reference"]):
        body, sig = fake().settle(ref)
        send_webhook(client, body, sig)
    drain()
    with SessionLocal() as db:
        allocated = db.scalar(select(func.count()).select_from(Payment).where(Payment.allocated.is_(True)))
        case = db.scalar(select(ReconciliationCase).where(ReconciliationCase.kind == "DUPLICATE_SETTLEMENT"))
        assert allocated == 1 and case is not None
        assert db.scalar(select(func.count()).select_from(Entitlement)) == 1


def test_order_expiry_and_cancel(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    with SessionLocal() as db:
        db.execute(text("UPDATE orders SET expires_at = now() - interval '1 minute'"))
        db.commit()
    r = c.post(f"/orders/{order['id']}/payments", idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORDER_EXPIRED"
    assert c.get(f"/orders/{order['id']}").json()["status"] == "EXPIRED"
    order2 = checkout(c, [p])
    r = c.post(f"/orders/{order2['id']}/cancel", idem=key())
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"


def test_discounts(client):
    (p,) = catalogue(client)
    fin = make_staff(client, ["finance_officer"])
    r = fin.post("/admin/discounts", {"code": "welcome10", "kind": "PERCENT", "value": 10, "max_redemptions": 1})
    assert r.status_code == 201 and r.json()["code"] == "WELCOME10"
    a, b = make_customer(client), make_customer(client)
    for cust in (a, b):
        cust.post("/cart/items", {"product_id": p["id"]})
    cart = a.put("/cart/discount", {"code": "WELCOME10"}).json()
    assert cart["discount_kobo"] == 25_000 and cart["total_kobo"] == 225_000
    b.put("/cart/discount", {"code": "WELCOME10"})
    order = a.post("/checkout", {}, idem=key()).json()
    assert order["discount_kobo"] == 25_000 and order["items"][0]["discount_kobo"] == 25_000
    r = b.post("/checkout", {}, idem=key())  # max redemptions reached
    assert r.status_code == 409 and r.json()["error"]["code"] == "DISCOUNT_INVALID"
    a.post(f"/orders/{order['id']}/cancel", idem=key())  # releases the reservation
    assert b.post("/checkout", {}, idem=key()).status_code == 201


def test_cross_account_access_rejected(client):
    (p,) = catalogue(client)
    owner, intruder = make_customer(client), make_customer(client)
    order, payment = pay(client, owner, [p])
    receipt = owner.get("/me/receipts").json()["items"][0]
    for path in (f"/orders/{order['id']}", f"/payments/{payment['id']}", f"/receipts/{receipt['id']}",
                 f"/receipts/{receipt['id']}/download"):
        assert intruder.get(path).status_code == 404
    assert intruder.post(f"/orders/{order['id']}/payments", idem=key()).status_code == 404
    support = make_staff(client, ["support_officer"])
    assert support.get(f"/receipts/{receipt['id']}").status_code == 200


def test_super_admin_may_approve_their_own_refund(client):
    """One person runs the business for now (owner's decision, 2026-12-31). Everyone else still needs a second person."""
    (p,) = catalogue(client)
    c = make_customer(client)
    _, payment = pay(client, c, [p])
    owner = make_staff(client, ["super_admin"])
    refund_id = owner.post(f"/payments/{payment['id']}/refunds", {"reason": "Charged twice"}, idem=key()).json()["id"]
    r = owner.post("/admin/refunds", {"refund_id": refund_id, "decision": "APPROVE"}, idem=key())
    assert r.status_code == 200 and r.json()["status"] == "PROCESSING", r.text
    assert r.json()["approved_by"] == r.json()["requested_by"]
    with SessionLocal() as db:
        details = db.scalar(text("SELECT details FROM audit_events WHERE action = 'refunds.approved'"))
        assert details["own_request"] is True
        assert db.scalar(text("SELECT owner_approved FROM refunds")) is True


def test_refund_maker_checker_and_completion(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order, payment = pay(client, c, [p])
    maker, checker = make_staff(client, ["finance_officer"]), make_staff(client, ["finance_officer"])
    r = maker.post(f"/payments/{payment['id']}/refunds", {"amount_kobo": 100_000, "reason": "Customer request"}, idem=key())
    assert r.status_code == 201 and r.json()["status"] == "PENDING_APPROVAL"
    refund_id = r.json()["id"]
    r = maker.post("/admin/refunds", {"refund_id": refund_id, "decision": "APPROVE"}, idem=key())
    assert r.status_code == 403 and r.json()["error"]["code"] == "MAKER_CHECKER"
    r = checker.post("/admin/refunds", {"refund_id": refund_id, "decision": "APPROVE"}, idem=key())
    assert r.status_code == 200 and r.json()["status"] == "PROCESSING"
    rid = next(iter(fake().refunds))
    body, sig = fake().complete_refund(rid)
    send_webhook(client, body, sig)
    drain()
    assert c.get(f"/payments/{payment['id']}").json()["status"] == "PARTIALLY_REFUNDED"
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PARTIALLY_REFUNDED"
    r = maker.post(f"/payments/{payment['id']}/refunds", {"amount_kobo": 200_000, "reason": "Too much"}, idem=key())
    assert r.status_code == 409 and r.json()["error"]["code"] == "REFUND_LIMIT_EXCEEDED"
    # remaining balance refund → fully refunded and access revoked
    r = maker.post(f"/payments/{payment['id']}/refunds", {"reason": "Remaining balance"}, idem=key())
    checker.post("/admin/refunds", {"refund_id": r.json()["id"], "decision": "APPROVE"}, idem=key())
    rid2 = [k for k in fake().refunds if k != rid][0]
    body, sig = fake().complete_refund(rid2)
    send_webhook(client, body, sig)
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "REFUNDED"
    with SessionLocal() as db:
        assert db.scalar(select(Entitlement.status)) == "REVOKED"
        # original payment and receipt preserved
        assert db.scalar(select(func.count()).select_from(Receipt)) == 1


def test_refund_requires_finance_permission_and_step_up(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    _, payment = pay(client, c, [p])
    admin = make_staff(client, ["administrator"])
    assert admin.post(f"/payments/{payment['id']}/refunds", {"reason": "nope nope"}, idem=key()).status_code == 403
    assert c.post(f"/payments/{payment['id']}/refunds", {"reason": "self refund"}, idem=key()).status_code == 403
    fin = make_staff(client, ["finance_officer"])
    with SessionLocal() as db:
        db.execute(text("UPDATE sessions SET step_up_at = now() - interval '1 hour'"))
        db.commit()
    r = fin.post(f"/payments/{payment['id']}/refunds", {"reason": "needs step up"}, idem=key())
    assert r.status_code == 403 and r.json()["error"]["code"] == "STEP_UP_REQUIRED"


def test_refund_provider_failure_creates_case(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    _, payment = pay(client, c, [p])
    maker, checker = make_staff(client, ["finance_officer"]), make_staff(client, ["finance_officer"])
    r = maker.post(f"/payments/{payment['id']}/refunds", {"reason": "Customer request"}, idem=key())
    fake().fail_next_refund = 1
    r = checker.post("/admin/refunds", {"refund_id": r.json()["id"], "decision": "APPROVE"}, idem=key())
    assert r.json()["status"] == "FAILED"
    cases = checker.get("/admin/reconciliation").json()
    assert cases["items"][0]["kind"] == "REFUND_FAILED"
    case_id = cases["items"][0]["id"]
    r = checker.post(f"/admin/reconciliation/{case_id}/resolve", {"action": "MARK_RESOLVED", "note": "Handled manually"},
                     idem=key())
    assert r.status_code == 200 and r.json()["status"] == "RESOLVED"


def test_receipt_snapshot_immutable(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    with SessionLocal() as db:
        try:
            db.execute(text("UPDATE receipts SET receipt_snapshot = '{}'::jsonb"))
            db.commit()
            raise AssertionError("should be immutable")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "immutable" in str(exc)
        db.execute(text("UPDATE receipts SET generation_status = 'PENDING'"))  # metadata may change
        db.commit()


def test_finance_reports_and_admin_views(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order, _ = pay(client, c, [p])
    fin = make_staff(client, ["finance_officer"])
    rep = fin.get("/admin/reports").json()
    assert rep["paid_orders"] == 1 and rep["gross_kobo"] == 250_000
    # business breakdowns for the dashboard charts
    assert rep["previous"] == {"paid_orders": 0, "gross_kobo": 0, "refunded_kobo": 0, "net_kobo": 0}
    assert [(t["product_id"], t["units"], t["revenue_kobo"]) for t in rep["top_products"]] == [(p["id"], 1, 250_000)]
    assert sum(c["revenue_kobo"] for c in rep["by_category"]) == 250_000
    detail = fin.get(f"/admin/orders/{order['id']}").json()
    assert detail["payments"][0]["status"] == "SUCCEEDED"
    assert c.get("/admin/orders").status_code == 403


def test_late_settlement_after_expiry_is_honoured(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    order = checkout(c, [p])
    payment = start_payment(c, order["id"])
    with SessionLocal() as db:
        db.execute(text("UPDATE orders SET expires_at = now() - interval '1 minute'"))
        db.commit()
    body, sig = fake().settle(payment["reference"])
    send_webhook(client, body, sig)
    drain()
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"


def test_unknown_reference_webhook(client):
    import json

    body = json.dumps({"event": "charge.success", "data": {"id": 9, "reference": "OTHER-REF", "status": "success",
                                                           "amount": 1000, "currency": "NGN"}}).encode()
    assert send_webhook(client, body, fake().sign(body)).status_code == 200
    drain()
    with SessionLocal() as db:
        assert db.scalar(select(WebhookEvent.status)) == "IGNORED"
        assert db.scalar(select(ReconciliationCase.kind)) == "UNKNOWN_REFERENCE"


def test_orders_listing(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    checkout(c, [p])
    assert c.get("/me/orders").json()["total"] == 1
    assert client.get(API + "/me/orders").status_code == 401
    _ = utcnow() + timedelta(seconds=1)


def test_short_ids_are_eight_digits_unique_and_linked(client):
    p1 = catalogue(client)[0]
    c = make_customer(client)
    order, payment = pay(client, c, [p1])
    assert re.fullmatch(r"\d{8}", payment["short_ref"])
    # the payment can be found by its short ID, and its receipt shows both 8-digit IDs
    admin_view = c.get(f"/payments/{payment['id']}").json()
    assert admin_view["short_ref"] == payment["short_ref"]
    receipt = c.get("/me/receipts").json()["items"][0]
    assert re.fullmatch(r"\d{8}", receipt["short_number"]) and receipt["payment_short_ref"] == payment["short_ref"]
    assert receipt["snapshot"]["payment_reference"] == payment["short_ref"]
    with SessionLocal() as db:
        try:  # the receipt's short number is part of the immutable record
            db.execute(text("UPDATE receipts SET short_number = '99999999'"))
            db.commit()
            raise AssertionError("should be immutable")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "immutable" in str(exc)
        try:  # and two payments can never share a short ID
            db.execute(text("UPDATE payments SET short_ref = '12345678'"))
            db.execute(text("INSERT INTO payments (id, order_id, user_id, provider, reference, short_ref, amount_kobo, "
                            "currency, status, allocated, attempt_number, refunded_kobo, created_at, updated_at) "
                            "SELECT gen_random_uuid(), order_id, user_id, provider, 'other-ref', '12345678', amount_kobo, "
                            "currency, 'FAILED', false, 2, 0, now(), now() FROM payments LIMIT 1"))
            db.commit()
            raise AssertionError("should be unique")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "uq_payments_short_ref" in str(exc)


def test_order_references_are_short_unique_and_searchable(client):
    from app.modules.commerce.service import _order_reference
    from tests.db import run

    async def many():
        from app.core.database import SessionLocal as AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            return [await _order_reference(db) for _ in range(300)]

    refs = run(many())
    assert len(set(refs)) == 300 and all(re.fullmatch(r"PZ[A-HJ-NP-Z2-9]{6}", r) for r in refs)
    (p,) = catalogue(client)[:1]
    c = make_customer(client)
    order, _ = pay(client, c, [p])
    with SessionLocal() as db:  # an order migrated from the long format stays findable by its old reference
        db.execute(text("UPDATE orders SET legacy_reference = 'PZ-261210-3QR87FBD' WHERE id = :i"), {"i": order["id"]})
        db.commit()
        try:
            db.execute(text("UPDATE orders SET order_reference = 'PZ-TOO-LONG' WHERE id = :i"), {"i": order["id"]})
            db.commit()
            raise AssertionError("format should be enforced")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "ck_orders_reference_format" in str(exc)
    receipt = c.get("/me/receipts").json()["items"][0]
    assert receipt["order_ref"] == order["order_reference"]
    owner = make_staff(client, ["super_admin"])
    for q in ("PZ-261210-3QR87FBD", order["order_reference"].lower()):
        found = owner.get(f"/admin/orders?reference={q}").json()["items"]
        assert [o["id"] for o in found] == [order["id"]]
