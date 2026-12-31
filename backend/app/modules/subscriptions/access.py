"""Candidate subscriptions: checkout, activation, access, expiry notices and revocation.

Rules:
- `activate` is called only by payments.confirm_payment, inside the transaction that records a payment verified with
  the provider. A database trigger refuses a subscription whose payment is not settled.
- Access is worked out from the dates on every check, so it ends on time even if no job runs.
- A new period waits for the current one to end only if the current one already covers the same examinations.
  Otherwise it starts at once, so an upgrade is usable immediately.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import exists, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, NotFound
from app.core.pagination import paginate
from app.core.schemas import PageParams
from app.core.text import plain_text
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.academic.models import Examination, ExaminationBody
from app.modules.audit import service as audit
from app.modules.commerce import service as commerce
from app.modules.commerce.models import Order, OrderStatus
from app.modules.subscriptions.models import (
    ExamSubscription,
    ExamSubscriptionOrder,
    ExamSubscriptionPlan,
    ExamSubscriptionPlanExamination,
)

REMINDER_BEFORE = timedelta(days=3)


@dataclass(frozen=True)
class Scope:
    everything: bool
    examination_ids: frozenset[uuid.UUID]

    def covers(self, other: Scope) -> bool:
        if self.everything:
            return True
        return not other.everything and other.examination_ids <= self.examination_ids


@dataclass(frozen=True)
class ReceiptLine:
    """Shaped like an order item, which is all the receipt service reads."""

    product_title_snapshot: str
    unit_price_kobo: int
    discount_kobo: int = 0


# --------------------------------------------------------------------------- reads
async def _scopes(db: AsyncSession, plan_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Scope]:
    ids = set(plan_ids)
    if not ids:
        return {}
    kinds = (await db.execute(select(ExamSubscriptionPlan.id, ExamSubscriptionPlan.scope_kind)
                              .where(ExamSubscriptionPlan.id.in_(ids)))).all()
    exams: dict[uuid.UUID, set[uuid.UUID]] = {}
    for plan_id, exam_id in await db.execute(
        select(ExamSubscriptionPlanExamination.plan_id, ExamSubscriptionPlanExamination.examination_id)
        .where(ExamSubscriptionPlanExamination.plan_id.in_(ids))
    ):
        exams.setdefault(plan_id, set()).add(exam_id)
    return {pid: Scope(kind == "ALL", frozenset(exams.get(pid, ()))) for pid, kind in kinds}


async def _active_examinations(db: AsyncSession) -> list[Examination]:
    return list(await db.scalars(
        select(Examination).join(ExaminationBody, ExaminationBody.id == Examination.body_id)
        .where(Examination.status == "ACTIVE", ExaminationBody.status == "ACTIVE")
        .order_by(Examination.name, Examination.id)))


async def _unended(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> list[ExamSubscription]:
    return list(await db.scalars(
        select(ExamSubscription)
        .where(ExamSubscription.user_id == user_id, ExamSubscription.status == "ACTIVE", ExamSubscription.ends_at > now)
        .order_by(ExamSubscription.starts_at, ExamSubscription.id)
        .execution_options(populate_existing=True)))


async def order_lines(db: AsyncSession, order_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ExamSubscriptionOrder]:
    ids = list(order_ids)
    if not ids:
        return {}
    rows = await db.scalars(select(ExamSubscriptionOrder).where(ExamSubscriptionOrder.order_id.in_(ids)))
    return {r.order_id: r for r in rows}


async def has_access(db: AsyncSession, user_id: uuid.UUID, examination_id: uuid.UUID) -> bool:
    """The check that guards interactive practice. PDF purchases are never consulted."""
    now = utcnow()
    listed = exists().where(ExamSubscriptionPlanExamination.plan_id == ExamSubscription.plan_id,
                            ExamSubscriptionPlanExamination.examination_id == examination_id)
    stmt = (
        select(ExamSubscription.id)
        .join(ExamSubscriptionPlan, ExamSubscriptionPlan.id == ExamSubscription.plan_id)
        .where(ExamSubscription.user_id == user_id, ExamSubscription.status == "ACTIVE",
               ExamSubscription.starts_at <= now, ExamSubscription.ends_at > now,
               or_(ExamSubscriptionPlan.scope_kind == "ALL", listed))
        .limit(1)
    )
    return await db.scalar(stmt) is not None


async def my_access(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    now = utcnow()
    subs = await _unended(db, user_id, now)
    scopes = await _scopes(db, (s.plan_id for s in subs))
    out = []
    for exam in await _active_examinations(db):
        wanted = Scope(False, frozenset({exam.id}))
        until = now
        for s in subs:  # ordered by start: follow the periods for as long as there is no gap
            if s.starts_at <= until and scopes[s.plan_id].covers(wanted):
                until = max(until, s.ends_at)
        out.append({"examination_id": exam.id, "code": exam.code, "name": exam.name, "has_access": until > now,
                    "access_until": until if until > now else None})
    return out


async def list_offers(db: AsyncSession) -> list[dict[str, Any]]:
    plans = list(await db.scalars(select(ExamSubscriptionPlan).where(ExamSubscriptionPlan.status == "APPROVED")
                                  .order_by(ExamSubscriptionPlan.price_kobo, ExamSubscriptionPlan.id)))
    scopes = await _scopes(db, (p.id for p in plans))
    active = {e.id: e for e in await _active_examinations(db)}
    out = []
    for p in plans:
        scope = scopes[p.id]
        if not active or not scope.examination_ids <= active.keys():
            continue  # checkout would refuse it
        exams = active.values() if scope.everything else [e for i, e in active.items() if i in scope.examination_ids]
        out.append({"id": p.id, "name": p.name, "price_kobo": p.price_kobo, "currency": p.currency,
                    "duration_days": p.duration_days, "scope_kind": p.scope_kind,
                    "examinations": [{"id": e.id, "code": e.code, "name": e.name} for e in exams]})
    return out


def _state(s: ExamSubscription, now: datetime) -> str:
    if s.status == "REVOKED":
        return "REVOKED"
    if s.ends_at <= now:
        return "EXPIRED"
    return "UPCOMING" if s.starts_at > now else "ACTIVE"


async def _out(db: AsyncSession, subs: list[ExamSubscription]) -> list[dict[str, Any]]:
    lines = await order_lines(db, (s.order_id for s in subs))
    refs = await commerce.order_references(db, [s.order_id for s in subs]) if subs else {}
    now = utcnow()
    return [{"id": s.id, "user_id": s.user_id, "plan_id": s.plan_id, "plan_name": lines[s.order_id].plan_name_snapshot,
             "price_kobo": lines[s.order_id].price_kobo, "order_id": s.order_id, "order_reference": refs[s.order_id],
             "state": _state(s, now), "starts_at": s.starts_at, "ends_at": s.ends_at, "revoked_at": s.revoked_at}
            for s in subs]


async def list_subscriptions(db: AsyncSession, params: PageParams, user_id: uuid.UUID | None) -> dict[str, Any]:
    stmt = select(ExamSubscription)
    if user_id is not None:
        stmt = stmt.where(ExamSubscription.user_id == user_id)
    page = await paginate(db, stmt.order_by(ExamSubscription.created_at.desc(), ExamSubscription.id), params)
    page["items"] = await _out(db, page["items"])
    return page


async def subscriptions_for_export(db: AsyncSession, user_id: uuid.UUID) -> list[ExamSubscription]:
    return list(await db.scalars(select(ExamSubscription).where(ExamSubscription.user_id == user_id)
                                 .order_by(ExamSubscription.starts_at)))


# --------------------------------------------------------------------------- checkout
async def _lock_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    """One change at a time to a candidate's periods. Always the last lock taken, after order and payment rows."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"exam_subscription:{user_id}"})


def _start_after(now: datetime, new: Scope, periods: list[tuple[datetime, Scope]]) -> datetime:
    return max([now, *(ends_at for ends_at, scope in periods if scope.covers(new))])


async def _next_start(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID, now: datetime) -> datetime:
    subs = await _unended(db, user_id, now)
    scopes = await _scopes(db, [plan_id, *(s.plan_id for s in subs)])
    return _start_after(now, scopes[plan_id], [(s.ends_at, scopes[s.plan_id]) for s in subs])


async def _buyable_plan(db: AsyncSession, plan_id: uuid.UUID, *, lock: bool = False) -> ExamSubscriptionPlan:
    plan = await db.get(ExamSubscriptionPlan, plan_id, with_for_update={"read": True} if lock else None)
    if plan is None or plan.status != "APPROVED":
        raise NotFound("This plan is not available.", code="PLAN_UNAVAILABLE")
    scope = (await _scopes(db, [plan.id]))[plan.id]
    active = {e.id for e in await _active_examinations(db)}
    if not active or not scope.examination_ids <= active:
        raise NotFound("This plan is not available.", code="PLAN_UNAVAILABLE")
    return plan


async def quote(db: AsyncSession, user_id: uuid.UUID, plan_id: uuid.UUID) -> dict[str, Any]:
    """What buying now would give. The real dates are fixed when the payment is verified."""
    plan = await _buyable_plan(db, plan_id)
    now = utcnow()
    starts_at = await _next_start(db, user_id, plan.id, now)
    return {"plan_id": plan.id, "price_kobo": plan.price_kobo, "currency": plan.currency, "starts_at": starts_at,
            "ends_at": starts_at + timedelta(days=plan.duration_days), "extends_current": starts_at > now}


async def checkout(db: AsyncSession, user: Any, plan_id: uuid.UUID, expected_price_kobo: int | None) -> Order:
    plan = await _buyable_plan(db, plan_id, lock=True)
    if expected_price_kobo is not None and expected_price_kobo != plan.price_kobo:
        raise Conflict("The price of this plan is different.", code="PRICE_CHANGED",
                       details={"price_kobo": plan.price_kobo})
    await _lock_user(db, user.id)
    open_order = await db.scalar(
        select(Order).join(ExamSubscriptionOrder, ExamSubscriptionOrder.order_id == Order.id)
        .where(Order.user_id == user.id, Order.status == OrderStatus.PENDING_PAYMENT, Order.expires_at > utcnow(),
               ExamSubscriptionOrder.plan_id == plan.id)
        .order_by(Order.created_at.desc()).limit(1))
    if open_order is not None:  # a second click must not leave two payable orders
        return open_order
    order = await commerce.create_subscription_order(db, user, plan.price_kobo, plan.id)
    db.add(ExamSubscriptionOrder(order_id=order.id, plan_id=plan.id, plan_name_snapshot=plan.name,
                                 price_kobo=plan.price_kobo, duration_days=plan.duration_days))
    await db.commit()
    return order


# --------------------------------------------------------------------------- activation and revocation
async def activate(db: AsyncSession, order: Any, payment: Any) -> tuple[ExamSubscription, list[ReceiptLine]]:
    """Give the paid-for period. The caller has verified the payment and commits."""
    line = (await order_lines(db, [order.id]))[order.id]
    await db.flush()  # the trigger reads the payment row
    await _lock_user(db, order.user_id)
    starts_at = await _next_start(db, order.user_id, line.plan_id, utcnow())
    sub = ExamSubscription(id=uuid.uuid4(), user_id=order.user_id, plan_id=line.plan_id, order_id=order.id,
                           payment_id=payment.id, status="ACTIVE", starts_at=starts_at,
                           ends_at=starts_at + timedelta(days=line.duration_days))
    db.add(sub)
    await db.flush()
    await emit(db, "subscription.activated", _event(sub, line), dedupe_key=f"subscription.activated:{sub.id}")
    audit.record(db, action="exam_subscription.activated", resource_type="exam_subscription", resource_id=sub.id,
                 details={"order_id": str(order.id), "payment_id": str(payment.id),
                          "starts_at": sub.starts_at.isoformat(), "ends_at": sub.ends_at.isoformat()})
    title = f"{line.plan_name_snapshot} ({line.duration_days} days of exam practice)"
    return sub, [ReceiptLine(title, line.price_kobo)]


def _event(sub: ExamSubscription, line: ExamSubscriptionOrder) -> dict[str, Any]:
    return {"subscription_id": sub.id, "user_id": sub.user_id, "plan_name": line.plan_name_snapshot,
            "starts_at": sub.starts_at.isoformat(), "ends_at": sub.ends_at.isoformat()}


async def _revoke(db: AsyncSession, sub: ExamSubscription, reason: str) -> None:
    now = utcnow()
    sub.status, sub.revoked_at, sub.revoke_reason = "REVOKED", now, reason[:200]
    await db.flush()
    await _close_gaps(db, sub.user_id, now)


async def _close_gaps(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    """Move waiting periods earlier when the one they waited for is gone. Their length never changes."""
    subs = await _unended(db, user_id, now)
    scopes = await _scopes(db, (s.plan_id for s in subs))
    placed: list[tuple[datetime, Scope]] = []
    for s in subs:
        scope = scopes[s.plan_id]
        if s.starts_at > now:
            starts_at = _start_after(now, scope, placed)
            if starts_at < s.starts_at:
                s.ends_at -= s.starts_at - starts_at
                s.starts_at = starts_at
        placed.append((s.ends_at, scope))
    await db.flush()


async def revoke_for_order(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID, reason: str) -> bool:
    """Called when a refund completes; the caller commits."""
    await _lock_user(db, user_id)
    sub = await db.scalar(select(ExamSubscription).where(ExamSubscription.order_id == order_id)
                          .with_for_update().execution_options(populate_existing=True))
    if sub is None or sub.status == "REVOKED":
        return False
    await _revoke(db, sub, reason)
    audit.record(db, action="exam_subscription.revoked", resource_type="exam_subscription", resource_id=sub.id,
                 details={"reason": reason})
    return True


async def admin_revoke(db: AsyncSession, actor_id: uuid.UUID, subscription_id: uuid.UUID, reason: str) -> dict[str, Any]:
    user_id = await db.scalar(select(ExamSubscription.user_id).where(ExamSubscription.id == subscription_id))
    if user_id is None:
        raise NotFound("Subscription not found.")
    await _lock_user(db, user_id)
    sub = await db.get(ExamSubscription, subscription_id, with_for_update=True, populate_existing=True)
    if sub.status == "REVOKED":
        raise Conflict("This subscription is already revoked.", code="ALREADY_REVOKED")
    if sub.ends_at <= utcnow():
        raise Conflict("This subscription has already ended.", code="SUBSCRIPTION_ENDED")
    reason = plain_text(reason)
    await _revoke(db, sub, reason)
    audit.record(db, action="exam_subscription.revoked", actor_id=actor_id, resource_type="exam_subscription",
                 resource_id=sub.id, details={"reason": reason})
    await db.commit()
    return (await _out(db, [sub]))[0]


# --------------------------------------------------------------------------- expiry notices (scheduled)
async def notify_expiry(db: AsyncSession, limit: int = 200) -> int:
    """One reminder before a period ends and one notice after, unless another period carries on from it.
    Notices only: access is decided by the dates."""
    now = utcnow()
    ending = (ExamSubscription.reminder_handled_at.is_(None)
              & (ExamSubscription.ends_at <= now + REMINDER_BEFORE)
              & (ExamSubscription.starts_at <= now)
              & (ExamSubscription.ends_at - ExamSubscription.starts_at > REMINDER_BEFORE))
    due = list(await db.scalars(
        select(ExamSubscription)
        .where(ExamSubscription.status == "ACTIVE", ExamSubscription.expiry_handled_at.is_(None),
               or_(ExamSubscription.ends_at <= now, ending))
        .order_by(ExamSubscription.ends_at).limit(limit).with_for_update(skip_locked=True)))
    lines = await order_lines(db, (s.order_id for s in due))
    sent = 0
    for s in due:
        ended = s.ends_at <= now
        if ended:
            s.expiry_handled_at = now
        s.reminder_handled_at = s.reminder_handled_at or now
        later = [o for o in await _unended(db, s.user_id, now) if o.id != s.id and o.ends_at > s.ends_at]
        scopes = await _scopes(db, [s.plan_id, *(o.plan_id for o in later)])
        if any(scopes[o.plan_id].covers(scopes[s.plan_id]) for o in later):
            continue
        kind = "subscription.expired" if ended else "subscription.expiring"
        await emit(db, kind, _event(s, lines[s.order_id]), dedupe_key=f"{kind}:{s.id}")
        sent += 1
    await db.commit()
    return sent

