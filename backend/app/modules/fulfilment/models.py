from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UUIDPk, check_in
from app.core.time import utcnow


class EntitlementStatus:
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class Entitlement(UUIDPk, Base):
    __tablename__ = "entitlements"
    __table_args__ = (
        CheckConstraint("used_count >= 0 AND used_count <= download_limit", name="quota_valid"),
        CheckConstraint("download_limit > 0", name="limit_positive"),
        CheckConstraint(check_in("status", (EntitlementStatus.ACTIVE, EntitlementStatus.REVOKED)), name="status_valid"),
        CheckConstraint(check_in("watermark_status", ("PENDING", "READY")), name="watermark_status_valid"),
        CheckConstraint("watermark_status <> 'READY' OR watermarked_object_key IS NOT NULL", name="ready_has_object"),
        CheckConstraint("watermark_status <> 'READY' OR file_version_id IS NOT NULL", name="ready_has_file"),
        CheckConstraint("(status = 'REVOKED') = (revoked_at IS NOT NULL)", name="revocation_consistent"),
        Index("ix_entitlements_user_product", "user_id", "product_id"),
        Index("ix_entitlements_user_created", "user_id", "created_at"),
        Index("ix_entitlements_awaiting_file", "product_id", postgresql_where=text("file_version_id IS NULL")),
    )
    order_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("order_items.id", ondelete="RESTRICT"), unique=True,
                                                     nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    file_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_files.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), default=EntitlementStatus.ACTIVE, nullable=False)
    download_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    used_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    watermark_status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    watermarked_object_key: Mapped[str | None] = mapped_column(String(400))
    watermark_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    revoked_at: Mapped[datetime | None]
    revoke_reason: Mapped[str | None] = mapped_column(String(200))


class DownloadGrant(UUIDPk, Base):
    __tablename__ = "download_grants"
    __table_args__ = (
        Index("ix_download_grants_user_id", "user_id"),
        Index("ix_download_grants_open", "expires_at", postgresql_where="used_at IS NULL"),
    )
    entitlement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entitlements.id", ondelete="RESTRICT"), nullable=False,
                                                      index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class DownloadEvent(UUIDPk, Base):
    """Download authorisation, redemption and security audit information (plan §6.7)."""

    __tablename__ = "download_events"
    __table_args__ = (
        CheckConstraint(check_in("event", ("GRANT_ISSUED", "REDEEMED", "DENIED", "GRANT_EXPIRED")), name="event_valid"),
        Index("ix_download_events_created_at", "created_at"),
        Index("ix_download_events_grant_id", "grant_id"),
    )
    entitlement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("entitlements.id", ondelete="SET NULL"), index=True)
    grant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("download_grants.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    event: Mapped[str] = mapped_column(String(24), nullable=False)  # GRANT_ISSUED | REDEEMED | DENIED
    detail: Mapped[str | None] = mapped_column(String(200))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
