"""Payments data access: payments, refunds, webhook events and reconciliation cases."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.repository import Repository
from app.modules.payments.models import (
    ACTIVE_PAYMENT_STATES,
    Payment,
    PaymentStatus,
    ReconciliationCase,
    Refund,
    RefundStatus,
    WebhookEvent,
)


class PaymentRepository(Repository[Payment]):
    model = Payment

    async def by_reference(self, reference: str | None) -> Payment | None:
        if not reference:
            return None
        return await self.db.scalar(select(Payment).where(Payment.reference == reference))

    async def active_for_order(self, order_id: uuid.UUID, *, lock: bool = False) -> Payment | None:
        stmt = select(Payment).where(Payment.order_id == order_id, Payment.status.in_(ACTIVE_PAYMENT_STATES))
        return await self.db.scalar(stmt.with_for_update() if lock else stmt)

    async def attempts(self, order_id: uuid.UUID) -> int:
        return await self.db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id == order_id)) or 0

    async def other_allocation(self, order_id: uuid.UUID, payment_id: uuid.UUID) -> uuid.UUID | None:
        return await self.db.scalar(select(Payment.id).where(Payment.order_id == order_id, Payment.allocated.is_(True),
                                                       Payment.id != payment_id))

    async def stale_in_flight_ids(self, stale_before: datetime, limit: int = 500) -> list[uuid.UUID]:
        return list(await self.db.scalars(select(Payment.id).where(
            (Payment.status == PaymentStatus.UNKNOWN)
            | (Payment.status.in_((PaymentStatus.PENDING, PaymentStatus.INITIALISING)) & (Payment.updated_at < stale_before))
        ).limit(limit)))

    async def for_order(self, order_id: uuid.UUID) -> list[Payment]:
        return await self.all(select(Payment).where(Payment.order_id == order_id).order_by(Payment.created_at))

    def user_stmt(self, user_id: uuid.UUID) -> Select:
        return select(Payment).where(Payment.user_id == user_id).order_by(Payment.created_at.desc())

    def admin_stmt(self, *, status: str | None, reference: str | None, user_id: uuid.UUID | None = None) -> Select:
        stmt = select(Payment)
        if user_id:
            stmt = stmt.where(Payment.user_id == user_id)
        if status:
            stmt = stmt.where(Payment.status == status)
        if reference:
            stmt = stmt.where((Payment.reference == reference) | (Payment.short_ref == reference))
        return stmt.order_by(Payment.created_at.desc())

    async def for_user(self, user_id: uuid.UUID) -> list[Payment]:
        return await self.all(select(Payment).where(Payment.user_id == user_id))

    async def totals_since(self, since: datetime, until: datetime | None = None) -> tuple[int, int, int]:
        q = (select(func.count(Payment.id), func.coalesce(func.sum(Payment.amount_kobo), 0),
                    func.coalesce(func.sum(Payment.refunded_kobo), 0))
             .where(Payment.allocated.is_(True), Payment.verified_at >= since))
        if until is not None:
            q = q.where(Payment.verified_at < until)
        row = (await self.db.execute(q)).one()
        return int(row[0]), int(row[1]), int(row[2])

    async def daily_since(self, since: datetime) -> list[Any]:
        return list((await self.db.execute(select(func.date(func.timezone("Africa/Lagos", Payment.verified_at)).label("day"), func.count(Payment.id),
                                           func.sum(Payment.amount_kobo))
                                    .where(Payment.allocated.is_(True), Payment.verified_at >= since)
                                    .group_by("day").order_by("day"))).all())


class RefundRepository(Repository[Refund]):
    model = Refund

    async def reserved_amount(self, payment_id: uuid.UUID) -> int:
        return int(await self.db.scalar(select(func.coalesce(func.sum(Refund.amount_kobo), 0)).where(
            Refund.payment_id == payment_id, Refund.status.in_((RefundStatus.PENDING_APPROVAL, RefundStatus.PROCESSING,
                                                                RefundStatus.COMPLETED)))) or 0)

    async def by_provider_id(self, provider_refund_id: str) -> Refund | None:
        return await self.db.scalar(select(Refund).where(Refund.provider_refund_id == provider_refund_id))

    async def by_reference(self, reference: str) -> Refund | None:
        return await self.db.scalar(select(Refund).where(Refund.reference == reference))

    async def processing_ids(self) -> list[uuid.UUID]:
        return list(await self.db.scalars(select(Refund.id).where(Refund.status == RefundStatus.PROCESSING)))

    async def for_order(self, order_id: uuid.UUID) -> list[Refund]:
        return await self.all(select(Refund).where(Refund.order_id == order_id).order_by(Refund.created_at))

    def stmt(self, status: str | None) -> Select:
        stmt = select(Refund)
        if status:
            stmt = stmt.where(Refund.status == status)
        return stmt.order_by(Refund.created_at.desc())

    async def open_count(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(Refund).where(
            Refund.status.in_((RefundStatus.PENDING_APPROVAL, RefundStatus.PROCESSING)))) or 0


class WebhookEventRepository(Repository[WebhookEvent]):
    model = WebhookEvent

    async def insert_if_new(self, values: dict[str, Any]) -> uuid.UUID | None:
        return (await self.db.execute(insert(WebhookEvent).values(**values)
                               .on_conflict_do_nothing(index_elements=["provider", "event_key"])
                               .returning(WebhookEvent.id))).scalar_one_or_none()


    def stmt(self, *, status: str | None, reference: str | None, event_type: str | None) -> Select:
        stmt = select(WebhookEvent)
        if status:
            stmt = stmt.where(WebhookEvent.status == status)
        if reference:
            stmt = stmt.where(WebhookEvent.reference == reference)
        if event_type:
            stmt = stmt.where(WebhookEvent.event_type == event_type)
        return stmt.order_by(WebhookEvent.received_at.desc())

    async def count_status(self, status: str) -> int:
        return await self.db.scalar(select(func.count()).select_from(WebhookEvent).where(WebhookEvent.status == status)) or 0

    async def for_reference(self, reference: str) -> list[WebhookEvent]:
        return await self.all(select(WebhookEvent).where(WebhookEvent.reference == reference)
                        .order_by(WebhookEvent.received_at))


class CaseRepository(Repository[ReconciliationCase]):
    model = ReconciliationCase

    async def for_payment(self, payment_id: uuid.UUID) -> list[ReconciliationCase]:
        return await self.all(select(ReconciliationCase).where(ReconciliationCase.payment_id == payment_id)
                        .order_by(ReconciliationCase.created_at))

    async def open_case(self, kind: str, payment_id: uuid.UUID) -> ReconciliationCase | None:
        return await self.db.scalar(select(ReconciliationCase).where(ReconciliationCase.kind == kind,
                                                               ReconciliationCase.payment_id == payment_id,
                                                               ReconciliationCase.status == "OPEN"))

    async def exists_for_reference(self, provider_reference: str) -> bool:
        return await self.db.scalar(select(ReconciliationCase.id).where(
            ReconciliationCase.provider_reference == provider_reference).limit(1)) is not None

    def stmt(self, status: str | None) -> Select:
        stmt = select(ReconciliationCase)
        if status:
            stmt = stmt.where(ReconciliationCase.status == status)
        return stmt.order_by(ReconciliationCase.created_at.desc())

    async def open_count(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(ReconciliationCase)
                              .where(ReconciliationCase.status == "OPEN")) or 0
