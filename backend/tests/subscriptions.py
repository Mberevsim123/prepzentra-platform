"""Subscription test helpers."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from app.modules.academic.exam_setup import seed_examinations
from app.modules.academic.models import Examination
from tests.db import SessionLocal, sync_engine
from tests.finance import fake, key, send_webhook, start_payment
from tests.helpers import ApiUser, drain, make_staff

PLANS = "/admin/exam-subscription-plans"


def seed_exams() -> dict[str, str]:
    with sync_engine.begin() as conn:
        seed_examinations(conn)
    with SessionLocal() as db:
        return {code: str(i) for i, code in db.execute(select(Examination.id, Examination.code))}


def make_plan(owner: ApiUser, *, days: int = 30, price: int = 150_000, exams: list[str] | None = None) -> dict:
    body = {"name": f"Plan {days}d", "price_kobo": price, "duration_days": days}
    if exams:
        body |= {"scope_kind": "SELECTED", "examination_ids": exams}
    r = owner.post(PLANS, body)
    assert r.status_code == 201, r.text
    r = owner.post(f"{PLANS}/{r.json()['id']}/approve")
    assert r.status_code == 200, r.text
    return r.json()


def subscribe_order(customer: ApiUser, plan: dict) -> dict:
    r = customer.post("/exam-subscriptions/checkout", {"plan_id": plan["id"]}, idem=key())
    assert r.status_code == 201, r.text
    return r.json()


def buy(client, customer: ApiUser, plan: dict) -> tuple[dict, dict]:
    """Checkout → initialise → customer pays → signed webhook → server verification."""
    order = subscribe_order(customer, plan)
    payment = start_payment(customer, order["id"])
    body, sig = fake().settle(payment["reference"])
    assert send_webhook(client, body, sig).status_code == 200
    drain()
    return order, payment


def subscriptions(customer: ApiUser) -> list[dict]:
    """Oldest period first."""
    return sorted(customer.get("/me/exam-subscriptions").json()["items"], key=lambda s: s["starts_at"])


def exam_access(customer: ApiUser) -> dict[str, dict]:
    return {a["code"]: a for a in customer.get("/me/exam-access").json()}


def when(value: str) -> datetime:
    return datetime.fromisoformat(value)


def shift(subscription_id: str, delta: timedelta) -> None:
    """Move a period in time, as if it had been bought earlier."""
    with SessionLocal() as db:
        db.execute(text("UPDATE exam_subscriptions SET starts_at = starts_at + :d, ends_at = ends_at + :d WHERE id = :i"),
                   {"d": delta, "i": uuid.UUID(subscription_id)})
        db.commit()


__all__ = ["PLANS", "buy", "exam_access", "make_plan", "make_staff", "seed_exams", "shift", "subscribe_order",
           "subscriptions", "when"]
