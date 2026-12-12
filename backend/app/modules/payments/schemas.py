from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.core.schemas import Kobo, ResponseModel, StrictModel
from app.modules.commerce.schemas import OrderOut


class RefundIn(StrictModel):
    amount_kobo: Kobo | None = Field(default=None, gt=0, description="Defaults to the remaining refundable balance")
    reason: str = Field(min_length=5, max_length=500)
    revoke_access: bool = True


class RefundDecisionIn(StrictModel):
    refund_id: uuid.UUID
    decision: Literal["APPROVE", "REJECT"]
    note: str | None = Field(default=None, max_length=500)


class ResolveIn(StrictModel):
    action: Literal["MARK_RESOLVED", "REFUND_PAYMENT", "RECHECK"]
    note: str = Field(min_length=5, max_length=1000)


class PaymentOut(ResponseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    reference: str
    short_ref: str  # the 8-digit payment ID shown to people
    status: str
    amount_kobo: int
    currency: str
    attempt_number: int
    authorization_url: str | None = None
    access_code: str | None = None
    refunded_kobo: int
    paid_at: datetime | None
    verified_at: datetime | None
    failure_reason: str | None


class RefundOut(ResponseModel):
    id: str
    payment_id: str
    order_id: str
    reference: str
    amount_kobo: int
    reason: str
    status: str
    revoke_access: bool
    requested_by: str
    approved_by: str | None
    decision_note: str | None
    failure_reason: str | None
    created_at: str
    completed_at: str | None


class CaseOut(ResponseModel):
    id: uuid.UUID
    kind: str
    status: str
    payment_id: uuid.UUID | None
    order_id: uuid.UUID | None
    provider_reference: str | None
    details: dict[str, Any] | None
    resolution: str | None
    resolution_action: str | None
    created_at: datetime
    resolved_at: datetime | None


class WebhookEventOut(ResponseModel):
    id: uuid.UUID
    provider: str
    event_type: str
    reference: str | None
    status: str
    note: str | None
    payload: dict[str, Any]
    payload_hash: str
    received_at: datetime
    processed_at: datetime | None


class OrderCancelIn(StrictModel):
    reason: str = Field(min_length=5, max_length=500)


class OrderCompleteIn(StrictModel):
    manual: bool = False  # record an offline payment when Paystack has none (super admin only)
    note: str | None = Field(default=None, max_length=300)


class OrderAccessIn(StrictModel):
    note: str = Field(min_length=3, max_length=300)


class OrderActionOut(ResponseModel):
    outcome: str | None = None
    granted: int | None = None
    revoked: int | None = None
    order: OrderOut


class PaymentDetailOut(ResponseModel):
    payment: PaymentOut
    refunds: list[RefundOut]
    reconciliation_cases: list[CaseOut]
    webhook_events: list[WebhookEventOut]


class VerifyOutcomeOut(ResponseModel):
    outcome: str
    payment: PaymentOut


class RefundSyncOut(ResponseModel):
    refund: RefundOut
