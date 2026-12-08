from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow
from app.core.types import EncryptedString

CONSENT_PURPOSES = ("marketing_email", "terms_and_privacy", "analytics")
SUPPORT_CATEGORIES = ("general", "payment", "download", "data_request", "account")
SUPPORT_STATUSES = ("OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED")


class ConsentRecord(UUIDPk, Base):
    """Append-only consent ledger: the latest row per (user, purpose) is the current state."""

    __tablename__ = "consent_records"
    __table_args__ = (
        CheckConstraint(check_in("purpose", CONSENT_PURPOSES), name="purpose_valid"),
        Index("ix_consent_records_user_purpose_time", "user_id", "purpose", "created_at"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(64), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(32), default="2026-12", nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class SupportRequest(UUIDPk, Timestamps, Base):
    __tablename__ = "support_requests"
    __table_args__ = (
        CheckConstraint(check_in("category", SUPPORT_CATEGORIES), name="category_valid"),
        CheckConstraint(check_in("status", SUPPORT_STATUSES), name="status_valid"),
        Index("ix_support_requests_status_created", "status", "created_at"),
        Index("ix_support_requests_user_created", "user_id", "created_at"),
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    # Free text routinely contains personal data (addresses, phone numbers, payment details): encrypted at rest.
    message: Mapped[str] = mapped_column(EncryptedString("support_requests.message"), nullable=False)
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("orders.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="OPEN", nullable=False)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolution: Mapped[str | None] = mapped_column(EncryptedString("support_requests.resolution"))
