from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UUIDPk, check_in
from app.core.time import utcnow
from app.core.types import EncryptedString


class NotificationStatus:
    PENDING = "PENDING"
    SENT = "SENT"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"          # permanent failure
    BOUNCED = "BOUNCED"
    COMPLAINED = "COMPLAINED"


NOTIFICATION_STATUSES = ("PENDING", "SENT", "DELIVERED", "FAILED", "BOUNCED", "COMPLAINED")
CATEGORIES = ("transactional", "security", "marketing", "operational")
CHANNELS = ("email", "sms")


class Notification(UUIDPk, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(check_in("status", NOTIFICATION_STATUSES), name="status_valid"),
        CheckConstraint(check_in("category", CATEGORIES), name="category_valid"),
        CheckConstraint(check_in("channel", CHANNELS), name="channel_valid"),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        Index("ix_notifications_status_created", "status", "created_at"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    channel: Mapped[str] = mapped_column(String(16), default="email", nullable=False)
    template: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(16), default="transactional", nullable=False)
    # The e-mail address / phone number is a copy of PII held outside the users table: encrypted at rest (AAD-bound to this column).
    recipient: Mapped[str] = mapped_column(EncryptedString("notifications.recipient"), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=NotificationStatus.PENDING, nullable=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    sent_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
