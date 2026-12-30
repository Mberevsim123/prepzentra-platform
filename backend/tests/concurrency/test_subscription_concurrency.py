"""Subscription races: double clicks, repeated confirmations, two payments at once, refund against renewal."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.payments import service as payments
from app.modules.subscriptions import access
from app.modules.subscriptions.models import ExamSubscription, ExamSubscriptionOrder
from tests.db import SessionLocal, run_db
from tests.finance import fake, key, start_payment
from tests.helpers import API, make_customer, make_staff
from tests.subscriptions import buy, make_plan, seed_exams, subscribe_order, subscriptions, when


def _parallel(jobs):
    barrier = threading.Barrier(len(jobs))

    def run(job):
        barrier.wait()
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def _count(model) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def _confirm(payment):
    return lambda: run_db(lambda db: payments.reconcile_payment(db, uuid.UUID(payment["id"])))


def test_double_clicks_leave_one_order_and_one_period(client):
    seed_exams()
    plan, customer = make_plan(make_staff(client, ["super_admin"])), make_customer(client)

    def click():
        return TestClient(client.app).post(f"{API}/exam-subscriptions/checkout", json={"plan_id": plan["id"]},
                                           headers=customer.headers(key()))

    results = _parallel([click] * 6)
    assert {r.status_code for r in results} == {201} and len({r.json()["id"] for r in results}) == 1
    assert _count(ExamSubscriptionOrder) == 1
    payment = start_payment(customer, results[0].json()["id"])
    fake().settle(payment["reference"])
    assert set(_parallel([_confirm(payment)] * 6)) == {"succeeded"}
    assert _count(ExamSubscription) == 1


def test_two_payments_confirmed_together_do_not_overlap(client):
    exams = seed_exams()
    owner, customer = make_staff(client, ["super_admin"]), make_customer(client)
    # different plans with the same cover, so both orders can be open at once
    started = []
    for days in (30, 45):
        plan = make_plan(owner, days=days, exams=[exams["UTME"]])
        payment = start_payment(customer, subscribe_order(customer, plan)["id"])
        fake().settle(payment["reference"])
        started.append(payment)
    assert _parallel([_confirm(p) for p in started]) == ["succeeded", "succeeded"]
    first, second = subscriptions(customer)
    assert second["starts_at"] == first["ends_at"]
    assert when(second["ends_at"]) - when(first["starts_at"]) == timedelta(days=75)


def test_revoking_while_a_renewal_is_confirmed_leaves_no_gap(client):
    seed_exams()
    plan, customer = make_plan(make_staff(client, ["super_admin"])), make_customer(client)
    order, _ = buy(client, customer, plan)
    renewal = start_payment(customer, subscribe_order(customer, plan)["id"])
    fake().settle(renewal["reference"])

    def revoke():
        async def go(db):
            await access.revoke_for_order(db, customer.user_id, uuid.UUID(order["id"]), "refund")
            await db.commit()

        run_db(go)

    _parallel([_confirm(renewal), revoke])
    states = {s["state"]: s for s in subscriptions(customer)}
    assert states.keys() == {"REVOKED", "ACTIVE"}
    assert when(states["ACTIVE"]["ends_at"]) - when(states["ACTIVE"]["starts_at"]) == timedelta(days=30)
