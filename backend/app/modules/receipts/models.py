from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Sequence, String, column, select, table
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.database import Base, UUIDPk, check_in
from app.core.time import utcnow

GENERATION_STATUSES = ("PENDING", "GENERATED", "FAILED")

receipt_number_seq = Sequence("receipt_number_seq", start=1, increment=1, metadata=Base.metadata)


class Receipt(UUIDPk, Base):
    """Financial receipt. `receipt_snapshot` and identity columns are immutable (trigger `receipts_immutable`)."""

    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint(check_in("generation_status", GENERATION_STATUSES), name="generation_status_valid"),
        CheckConstraint("amount_kobo > 0", name="amount_positive"),
        CheckConstraint("currency = upper(currency)", name="currency_upper"),
        CheckConstraint("generation_attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("generation_status <> 'GENERATED' OR (object_key IS NOT NULL AND checksum IS NOT NULL "
                        "AND generated_at IS NOT NULL)", name="generated_complete"),
        CheckConstraint("short_number ~ '^[0-9]{8}$'", name="short_number_digits"),
        Index("ix_receipts_user_issued", "user_id", "issued_at"),  # serves "my receipts" newest-first
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id", ondelete="RESTRICT"), unique=True, nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    short_number: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)  # the 8 digits people see
    amount_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    receipt_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    object_key: Mapped[str | None] = mapped_column(String(400))
    checksum: Mapped[str | None] = mapped_column(String(64))
    generation_status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    generation_attempts: Mapped[int] = mapped_column(default=0, nullable=False)
    generated_at: Mapped[datetime | None]
    issued_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


# The payment's 8-digit ID, loaded with each receipt. A lightweight table construct keeps this module independent of
# the payments module's models.
_payments = table("payments", column("id"), column("short_ref"))
_orders = table("orders", column("id"), column("order_reference"))
Receipt.payment_short_ref = column_property(  # type: ignore[attr-defined]
    select(_payments.c.short_ref).where(_payments.c.id == Receipt.payment_id).scalar_subquery(),
    expire_on_flush=False)  # a payment's short ID never changes: keep it when the receipt row is updated
# The order's current (short) reference; older receipt snapshots hold the long reference it had when issued.
Receipt.order_ref = column_property(  # type: ignore[attr-defined]
    select(_orders.c.order_reference).where(_orders.c.id == Receipt.order_id).scalar_subquery(),
    expire_on_flush=False)
