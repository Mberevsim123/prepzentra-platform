"""Phase 2: subscription checkout, verified activation, renewal, expiry, refunds and separation from PDF sales."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import settings
from app.core.time import utcnow
from app.modules.audit.models import AuditEvent
from app.modules.fulfilment.models import Entitlement
from app.modules.payments import service as payments
from app.modules.subscriptions import access
from app.modules.subscriptions.models import ExamSubscription, ExamSubscriptionOrder
from tests.db import SessionLocal, run_db
from tests.finance import catalogue, checkout, fake, key, pay, send_webhook, start_payment
from tests.helpers import API, drain, make_customer, make_staff
from tests.subscriptions import (
    PLANS,
    buy,
    exam_access,
    make_plan,
    seed_exams,
    shift,
    subscribe_order,
    subscriptions,
    when,
)

SUBS = "/admin/exam-subscriptions"
SLACK = timedelta(minutes=2)


@pytest.fixture
def exams():
    return seed_exams()


@pytest.fixture
def owner(client):
    return make_staff(client, ["super_admin"])


def count(model) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def code(response) -> str:
    return response.json()["error"]["code"]


def mails(template: str) -> int:
    with SessionLocal() as db:
        return db.scalar(text("SELECT count(*) FROM notifications WHERE template = :t AND channel = 'email'"), {"t": template})


def refund(client, owner, customer, payment, amount=None, revoke=True):
    """Request (as the owner), approve (as finance), then the provider reports it processed."""
    before = set(fake().refunds)
    finance = make_staff(client, ["finance_officer"])
    body = {"reason": "customer asked", "revoke_access": revoke} | ({"amount_kobo": amount} if amount else {})
    r = owner.post(f"/payments/{payment['id']}/refunds", body, idem=key())
    assert r.status_code == 201, r.text
    r = finance.post("/admin/refunds", {"refund_id": r.json()["id"], "decision": "APPROVE"}, idem=key())
    assert r.status_code == 200 and r.json()["status"] == "PROCESSING", r.text
    states = [s["state"] for s in subscriptions(customer)]
    assert "ACTIVE" in states  # nothing is taken away until the money has gone back
    (refund_id,) = set(fake().refunds) - before
    body, sig = fake().complete_refund(refund_id)
    assert send_webhook(client, body, sig).status_code == 200
    drain()


# --------------------------------------------------------------------------- offers and checkout
def test_only_approved_plans_are_offered(client, exams, owner):
    draft = owner.post(PLANS, {"name": "Draft", "price_kobo": 90_000, "duration_days": 7}).json()
    jamb = make_plan(owner, price=100_000, exams=[exams["UTME"]])
    everything = make_plan(owner, price=200_000)
    offers = client.get(f"{API}/exam-subscription-plans").json()
    assert [o["id"] for o in offers] == [jamb["id"], everything["id"]]
    assert [e["code"] for e in offers[0]["examinations"]] == ["UTME"] and len(offers[1]["examinations"]) == 3
    assert not {"created_by", "reviewed_by"} & offers[0].keys()
    customer = make_customer(client)
    owner.post(f"{PLANS}/{everything['id']}/archive")
    for plan_id in (draft["id"], everything["id"], str(uuid.uuid4())):
        r = customer.post("/exam-subscriptions/checkout", {"plan_id": plan_id}, idem=key())
        assert r.status_code == 404 and code(r) == "PLAN_UNAVAILABLE"
        assert customer.get("/me/exam-subscriptions/quote", params={"plan_id": plan_id}).status_code == 404


def test_checkout_prices_on_the_server_and_reuses_an_open_order(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    path = "/exam-subscriptions/checkout"
    assert customer.post(path, {"plan_id": plan["id"]}).status_code == 400  # needs an idempotency key
    assert customer.post(path, {"plan_id": plan["id"], "price_kobo": 1}, idem=key()).status_code == 422
    r = customer.post(path, {"plan_id": plan["id"], "expected_price_kobo": 1}, idem=key())
    assert code(r) == "PRICE_CHANGED"
    k = key()
    order = customer.post(path, {"plan_id": plan["id"]}, idem=k).json()
    assert order["sale_kind"] == "EXAM_SUBSCRIPTION" and order["total_kobo"] == plan["price_kobo"]
    assert order["items"] == [] and order["subscription"]["duration_days"] == 30
    assert customer.post(path, {"plan_id": plan["id"]}, idem=k).json()["id"] == order["id"]
    assert subscribe_order(customer, plan)["id"] == order["id"]
    assert count(ExamSubscriptionOrder) == 1
    other = make_customer(client)
    assert other.get(f"/orders/{order['id']}").status_code == 404


def test_plan_price_must_be_chargeable(client, exams, owner):
    assert owner.post(PLANS, {"name": "Too cheap", "price_kobo": 4_999, "duration_days": 7}).status_code == 422


# --------------------------------------------------------------------------- activation
def test_verified_payment_activates_once_with_receipt_and_emails(client, exams, owner):
    plan, customer = make_plan(owner, exams=[exams["UTME"]]), make_customer(client)
    assert not any(a["has_access"] for a in exam_access(customer).values())
    order, payment = buy(client, customer, plan)
    (sub,) = subscriptions(customer)
    assert sub["state"] == "ACTIVE" and sub["order_id"] == order["id"]
    assert when(sub["ends_at"]) - when(sub["starts_at"]) == timedelta(days=30)
    assert abs(when(sub["starts_at"]) - utcnow()) < SLACK
    got = exam_access(customer)
    assert got["UTME"]["has_access"] and got["UTME"]["access_until"] == sub["ends_at"]
    assert not got["WASSCE"]["has_access"] and not got["SSCE"]["has_access"]
    assert run_db(lambda db: access.has_access(db, customer.user_id, uuid.UUID(exams["UTME"]))) is True
    assert run_db(lambda db: access.has_access(db, customer.user_id, uuid.UUID(exams["SSCE"]))) is False
    assert customer.get(f"/orders/{order['id']}").json()["status"] == "PAID"
    (receipt,) = customer.get("/me/receipts").json()["items"]
    assert receipt["amount_kobo"] == plan["price_kobo"]
    assert receipt["snapshot"]["items"][0]["title"] == "Plan 30d (30 days of exam practice)"
    assert receipt["generation_status"] == "GENERATED"
    assert mails("subscription_activated") == 1 and mails("payment_confirmation") == 1
    # the same payment reported again changes nothing
    body, sig = fake().settle(payment["reference"])
    send_webhook(client, body, sig)
    run_db(lambda db: payments.reconcile_payment(db, uuid.UUID(payment["id"])))
    drain()
    assert subscriptions(customer) == [sub]
    with SessionLocal() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.action == "exam_subscription.activated"))
        assert event.details["payment_id"] == payment["id"]


def test_returning_from_checkout_without_paying_activates_nothing(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    payment = start_payment(customer, subscribe_order(customer, plan)["id"])
    r = customer.get(f"/payments/{payment['id']}", params={"refresh": True})  # what the return page calls
    assert r.status_code == 200 and r.json()["status"] == "PENDING"
    body, _ = fake().settle(payment["reference"])
    assert send_webhook(client, body, "forged").status_code == 403
    assert subscriptions(customer) == []


def test_missed_webhook_is_recovered_by_verification(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    payment = start_payment(customer, subscribe_order(customer, plan)["id"])
    fake().settle(payment["reference"])  # paid, but the webhook never arrives
    assert customer.get(f"/payments/{payment['id']}", params={"refresh": True}).json()["status"] == "SUCCEEDED"
    assert [s["state"] for s in subscriptions(customer)] == ["ACTIVE"]


def test_wrong_amount_never_activates(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    payment = start_payment(customer, subscribe_order(customer, plan)["id"])
    body, sig = fake().settle(payment["reference"], amount_kobo=100)
    send_webhook(client, body, sig)
    drain()
    assert subscriptions(customer) == [] and customer.get("/me/receipts").json()["total"] == 0


def test_late_payment_on_an_expired_order_still_gives_the_period(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    order = subscribe_order(customer, plan)
    payment = start_payment(customer, order["id"])
    with SessionLocal() as db:
        db.execute(text("UPDATE orders SET status = 'EXPIRED', expires_at = now() - interval '1 day' WHERE id = :i"),
                   {"i": order["id"]})
        db.commit()
    owner.post(f"{PLANS}/{plan['id']}/archive")  # withdrawing the plan does not cheat someone who paid
    body, sig = fake().settle(payment["reference"])
    send_webhook(client, body, sig)
    drain()
    assert [s["state"] for s in subscriptions(customer)] == ["ACTIVE"]


def test_owner_can_record_an_offline_payment(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    order = subscribe_order(customer, plan)
    finance = make_staff(client, ["finance_officer"])
    path = f"/admin/orders/{order['id']}/complete"
    assert finance.post(path, {"manual": True, "note": "bank transfer"}).status_code == 403
    assert finance.post(path, {}).json()["outcome"] == "not_paid" and subscriptions(customer) == []
    assert owner.post(path, {"manual": True, "note": "bank transfer ref 4471"}).json()["outcome"] == "manual"
    assert [s["state"] for s in subscriptions(customer)] == ["ACTIVE"]


def test_database_refuses_a_subscription_without_its_own_payment(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    order = subscribe_order(customer, plan)
    payment = start_payment(customer, order["id"])  # started, not paid
    paid_order, paid = buy(client, make_customer(client), plan)

    def attempt(**ids):
        now = utcnow()
        with SessionLocal() as db, pytest.raises(DBAPIError, match="verified payment"):
            db.add(ExamSubscription(user_id=customer.user_id, plan_id=uuid.UUID(plan["id"]), status="ACTIVE",
                                    starts_at=now, ends_at=now + timedelta(days=30),
                                    **{k: uuid.UUID(v) for k, v in ids.items()}))
            db.flush()

    attempt(order_id=order["id"], payment_id=payment["id"])
    attempt(order_id=order["id"], payment_id=paid["id"])
    attempt(order_id=paid_order["id"], payment_id=paid["id"])  # someone else's payment
    with SessionLocal() as db, pytest.raises(DBAPIError, match="cannot be moved"):
        db.execute(text("UPDATE exam_subscriptions SET user_id = :u"), {"u": customer.user_id})


# --------------------------------------------------------------------------- renewal
def test_early_renewal_starts_when_the_current_period_ends(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    buy(client, customer, plan)
    quote = customer.get("/me/exam-subscriptions/quote", params={"plan_id": plan["id"]}).json()
    first = subscriptions(customer)[0]
    assert quote["extends_current"] is True and quote["starts_at"] == first["ends_at"]
    buy(client, customer, plan)
    first, second = subscriptions(customer)
    assert (first["state"], second["state"]) == ("ACTIVE", "UPCOMING")
    assert second["starts_at"] == first["ends_at"]
    assert exam_access(customer)["SSCE"]["access_until"] == second["ends_at"]


def test_renewal_after_a_lapse_starts_now(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    buy(client, customer, plan)
    shift(subscriptions(customer)[0]["id"], timedelta(days=-40))
    assert not exam_access(customer)["UTME"]["has_access"]
    buy(client, customer, plan)
    old, new = subscriptions(customer)
    assert (old["state"], new["state"]) == ("EXPIRED", "ACTIVE") and abs(when(new["starts_at"]) - utcnow()) < SLACK


def test_only_a_plan_that_already_covers_the_exams_delays_the_start(client, exams, owner):
    jamb = make_plan(owner, exams=[exams["UTME"]])
    waec = make_plan(owner, exams=[exams["WASSCE"]])
    everything = make_plan(owner, days=60)
    customer = make_customer(client)
    for plan in (jamb, waec, everything):  # each adds an exam the candidate could not use yet
        buy(client, customer, plan)
        assert abs(max(when(s["starts_at"]) for s in subscriptions(customer)) - utcnow()) < SLACK
    buy(client, customer, jamb)  # already covered for 60 days
    whole = next(s for s in subscriptions(customer) if s["plan_id"] == everything["id"])
    assert subscriptions(customer)[-1]["starts_at"] == whole["ends_at"]


# --------------------------------------------------------------------------- refunds and revocation
def test_full_refund_ends_access_and_brings_the_next_period_forward(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    order, payment = buy(client, customer, plan)
    buy(client, customer, plan)
    refund(client, owner, customer, payment)
    revoked, moved = subscriptions(customer)
    if revoked["state"] != "REVOKED":
        revoked, moved = moved, revoked
    assert revoked["order_id"] == order["id"] and revoked["state"] == "REVOKED"
    assert moved["state"] == "ACTIVE" and abs(when(moved["starts_at"]) - utcnow()) < SLACK
    assert when(moved["ends_at"]) - when(moved["starts_at"]) == timedelta(days=30)
    assert customer.get(f"/orders/{order['id']}").json()["status"] == "REFUNDED"
    refund(client, owner, customer, customer.get("/me/payments").json()["items"][0])
    assert not any(a["has_access"] for a in exam_access(customer).values())


def test_partial_refund_and_refund_keeping_access_leave_the_period(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    _, payment = buy(client, customer, plan)
    refund(client, owner, customer, payment, amount=50_000)
    assert subscriptions(customer)[0]["state"] == "ACTIVE"
    refund(client, owner, customer, payment, revoke=False)
    assert subscriptions(customer)[0]["state"] == "ACTIVE"


def test_staff_revoke_and_list(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    buy(client, customer, plan)
    support, editor = make_staff(client, ["support_officer"]), make_staff(client, ["editor"])
    params = {"user_id": str(customer.user_id)}
    (sub,) = support.get(SUBS, params=params).json()["items"]
    assert sub["user_id"] == str(customer.user_id)
    path, body = f"{SUBS}/{sub['id']}/revoke", {"reason": "account shared publicly"}
    for user in (customer, support, editor):
        assert user.post(path, body).status_code == 403
    assert editor.get(SUBS).status_code == 403
    finance = make_staff(client, ["finance_officer"])
    assert finance.post(path, body).json()["state"] == "REVOKED"
    assert code(finance.post(path, body)) == "ALREADY_REVOKED"
    assert not exam_access(customer)["UTME"]["has_access"]


# --------------------------------------------------------------------------- separation from PDF sales
def test_pdf_and_subscription_purchases_do_not_unlock_each_other(client, exams, owner):
    plan = make_plan(owner)
    [product] = catalogue(client)
    reader, candidate = make_customer(client), make_customer(client)
    pay(client, reader, [product])
    assert subscriptions(reader) == [] and not any(a["has_access"] for a in exam_access(reader).values())
    order, _ = buy(client, candidate, plan)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Entitlement)
                         .where(Entitlement.user_id == candidate.user_id)) == 0
    assert candidate.get("/me/entitlements").json()["total"] == 0
    for action, body in (("grant-access", {"note": "goodwill gesture"}), ("revoke-access", {"note": "not needed"})):
        r = owner.post(f"/admin/orders/{order['id']}/{action}", body)
        assert r.status_code == 409 and code(r) == "ORDER_KIND_UNSUPPORTED", action
    cart_order = checkout(candidate, [product])  # buying a PDF is unaffected
    assert cart_order["sale_kind"] == "DIGITAL_PRODUCT" and cart_order["subscription"] is None


# --------------------------------------------------------------------------- expiry notices and privacy
def test_expiry_notices_are_sent_once_and_not_after_renewal(client, exams, owner):
    plan = make_plan(owner)
    leaving, renewing = make_customer(client), make_customer(client)
    for c in (leaving, renewing, renewing):
        buy(client, c, plan)
    run = lambda: (run_db(access.notify_expiry), drain())  # noqa: E731
    run()
    assert mails("subscription_expiring") == 0
    for c in (leaving, renewing):
        for s in subscriptions(c):
            shift(s["id"], timedelta(days=-28))
    run()
    run()
    assert mails("subscription_expiring") == 1
    for c in (leaving, renewing):
        for s in subscriptions(c):
            shift(s["id"], timedelta(days=-3))
    run()
    run()
    assert mails("subscription_expired") == 1 and mails("subscription_expiring") == 1
    assert not exam_access(leaving)["UTME"]["has_access"] and exam_access(renewing)["UTME"]["has_access"]


def test_access_ends_on_time_without_any_job(client, exams, owner):
    plan, customer = make_plan(owner), make_customer(client)
    buy(client, customer, plan)
    shift(subscriptions(customer)[0]["id"], timedelta(days=-30, seconds=-1))
    assert run_db(lambda db: access.has_access(db, customer.user_id, uuid.UUID(exams["UTME"]))) is False
    assert subscriptions(customer)[0]["state"] == "EXPIRED"


def test_data_export_includes_subscriptions(client, exams, owner):
    from app.modules.operations.service import data_export

    plan, customer = make_plan(owner), make_customer(client)
    buy(client, customer, plan)
    out = run_db(lambda db: data_export(db, customer.user_id))
    assert out["exam_subscriptions"][0]["plan_id"] == plan["id"]


def test_refund_threshold_setting_is_respected(client, exams, owner):
    """Guards the helper above: refunds here must go through approval, not the automatic path."""
    assert settings.REFUND_AUTO_APPROVAL_LIMIT_KOBO < 50_000
