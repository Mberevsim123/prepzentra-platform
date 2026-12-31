from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class PaymentStatus:
    CREATED = "CREATED"
    INITIALISING = "INITIALISING"
    PENDING = "PENDING"
    UNKNOWN = "UNKNOWN"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    REFUNDED = "REFUNDED"


ACTIVE_PAYMENT_STATES = (PaymentStatus.CREATED, PaymentStatus.INITIALISING, PaymentStatus.PENDING, PaymentStatus.UNKNOWN)
SETTLED_PAYMENT_STATES = (PaymentStatus.SUCCEEDED, PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED)

PAYMENT_TRANSITIONS: dict[str, set[str]] = {
    PaymentStatus.CREATED: {PaymentStatus.INITIALISING, PaymentStatus.FAILED},
    PaymentStatus.INITIALISING: {PaymentStatus.PENDING, PaymentStatus.UNKNOWN, PaymentStatus.FAILED, PaymentStatus.SUCCEEDED},
    PaymentStatus.PENDING: {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED, PaymentStatus.EXPIRED, PaymentStatus.UNKNOWN},
    PaymentStatus.UNKNOWN: {PaymentStatus.PENDING, PaymentStatus.SUCCEEDED, PaymentStatus.FAILED, PaymentStatus.EXPIRED},
    # A provider may settle after we gave up on an attempt; the settlement is still recorded (plan §6.5).
    PaymentStatus.FAILED: {PaymentStatus.SUCCEEDED},
    PaymentStatus.EXPIRED: {PaymentStatus.SUCCEEDED},
    PaymentStatus.SUCCEEDED: {PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED},
    PaymentStatus.PARTIALLY_REFUNDED: {PaymentStatus.PARTIALLY_REFUNDED, PaymentStatus.REFUNDED},
    PaymentStatus.REFUNDED: set(),
}


class Payment(UUIDPk, Timestamps, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "reference"),
        UniqueConstraint("provider", "provider_transaction_id"),
        # Database policy: at most one in-flight payment attempt per order (plan §6.5).
        Index("uq_payments_one_active_per_order", "order_id", unique=True,
              postgresql_where="status IN ('CREATED','INITIALISING','PENDING','UNKNOWN')"),
        # Unique accepted-payment allocation per order (plan §10.5).
        Index("uq_payments_one_allocation_per_order", "order_id", unique=True, postgresql_where="allocated"),
        Index("ix_payments_reconcile", "status", "updated_at",
              postgresql_where="status IN ('INITIALISING','PENDING','UNKNOWN')"),
        CheckConstraint("amount_kobo > 0", name="amount_positive"),
        CheckConstraint("refunded_kobo >= 0 AND refunded_kobo <= amount_kobo", name="refund_within_amount"),
        CheckConstraint("currency = 'NGN'", name="currency_ngn"),
        CheckConstraint(check_in("status", tuple(PAYMENT_TRANSITIONS)), name="status_valid"),
        CheckConstraint("NOT allocated OR status IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED')",
                        name="allocated_is_settled"),
        CheckConstraint("status NOT IN ('SUCCEEDED','PARTIALLY_REFUNDED','REFUNDED') OR verified_at IS NOT NULL",
                        name="settled_is_verified"),
        CheckConstraint("attempt_number >= 1", name="attempt_positive"),
        CheckConstraint("short_ref ~ '^[0-9]{8}$'", name="short_ref_digits"),
        Index("ix_payments_user_created", "user_id", "created_at"),
        Index("ix_payments_created_at", "created_at"),
        Index("ix_payments_allocated_verified", "verified_at", postgresql_where="allocated"),
    )
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    reference: Mapped[str] = mapped_column(String(64), nullable=False)  # sent to Paystack (8 digits for new payments)
    # The ID people see: exactly 8 digits, unique. Equal to `reference` for payments created since 0009.
    short_ref: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)
    provider_transaction_id: Mapped[str | None] = mapped_column(String(64))
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=PaymentStatus.CREATED, nullable=False)
    allocated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    authorization_url: Mapped[str | None] = mapped_column(String(500))
    access_code: Mapped[str | None] = mapped_column(String(100))
    channel: Mapped[str | None] = mapped_column(String(32))
    provider_status: Mapped[str | None] = mapped_column(String(32))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    refunded_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    paid_at: Mapped[datetime | None]
    verified_at: Mapped[datetime | None]
    last_checked_at: Mapped[datetime | None]


class RefundStatus:
    PENDING_APPROVAL = "PENDING_APPROVAL"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


REFUND_STATUSES = (RefundStatus.PENDING_APPROVAL, RefundStatus.PROCESSING, RefundStatus.COMPLETED,
                   RefundStatus.FAILED, RefundStatus.REJECTED)


class Refund(UUIDPk, Timestamps, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount_kobo > 0", name="amount_positive"),
        Index("ix_refunds_open", "status", postgresql_where="status IN ('PENDING_APPROVAL','PROCESSING')"),
        Index("ix_refunds_created_at", "created_at"),
        CheckConstraint(check_in("status", REFUND_STATUSES), name="status_valid"),
        CheckConstraint("status <> 'COMPLETED' OR completed_at IS NOT NULL", name="completed_has_timestamp"),
        # Maker-checker in the database: nobody approves their own refund unless the policy threshold
        # auto-approved it or they are the super admin (owner's decision, 2026-12-31).
        CheckConstraint("approved_by IS NULL OR approved_by <> requested_by OR auto_approved OR owner_approved",
                        name="maker_checker"),
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=RefundStatus.PENDING_APPROVAL, nullable=False)
    revoke_access: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    owner_approved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decision_note: Mapped[str | None] = mapped_column(String(500))
    provider_refund_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    provider_status: Mapped[str | None] = mapped_column(String(32))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    completed_at: Mapped[datetime | None]


class FinancialIdempotency(UUIDPk, Base):
    __tablename__ = "financial_idempotency"
    __table_args__ = (
        UniqueConstraint("actor_id", "operation", "key"),
        Index("ix_idem_expiry", "expires_at", postgresql_where="state = 'COMPLETED'"),
        CheckConstraint(check_in("state", ("IN_PROGRESS", "COMPLETED", "ERROR")), name="state_valid"),
    )
    actor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)  # IN_PROGRESS | COMPLETED | ERROR
    resource_id: Mapped[str | None] = mapped_column(String(64))
    response_code: Mapped[int | None] = mapped_column(Integer)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)


class WebhookEvent(UUIDPk, Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "event_key"),
        CheckConstraint(check_in("status", ("RECEIVED", "PROCESSED", "IGNORED")), name="status_valid"),
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    event_key: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(64), index=True)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="RECEIVED", nullable=False)  # RECEIVED|PROCESSED|IGNORED
    note: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None]


class ReconciliationCase(UUIDPk, Base):
    __tablename__ = "reconciliation_cases"
    __table_args__ = (
        Index("uq_recon_open_case", "kind", "payment_id", unique=True, postgresql_where="status = 'OPEN'"),
        Index("ix_recon_status_created", "status", "created_at"),
        Index("ix_recon_provider_reference", "provider_reference"),
        CheckConstraint(check_in("status", ("OPEN", "RESOLVED")), name="status_valid"),
        CheckConstraint("status <> 'RESOLVED' OR (resolved_by IS NOT NULL AND resolved_at IS NOT NULL)",
                        name="resolution_complete"),
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="OPEN", nullable=False)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    provider_reference: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    resolution: Mapped[str | None] = mapped_column(String(1000))
    resolution_action: Mapped[str | None] = mapped_column(String(32))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
