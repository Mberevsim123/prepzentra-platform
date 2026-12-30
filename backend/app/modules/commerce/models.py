from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class OrderStatus:
    PENDING_PAYMENT = "PENDING_PAYMENT"
    PAID = "PAID"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"
    PARTIALLY_REFUNDED = "PARTIALLY_REFUNDED"
    REFUNDED = "REFUNDED"


ORDER_TRANSITIONS: dict[str, set[str]] = {
    OrderStatus.PENDING_PAYMENT: {OrderStatus.PAID, OrderStatus.CANCELLED, OrderStatus.EXPIRED},
    # A verified settlement that arrives late may still complete an expired/cancelled order (customer paid).
    OrderStatus.EXPIRED: {OrderStatus.PAID},
    OrderStatus.CANCELLED: {OrderStatus.PAID},
    OrderStatus.PAID: {OrderStatus.PARTIALLY_REFUNDED, OrderStatus.REFUNDED},
    OrderStatus.PARTIALLY_REFUNDED: {OrderStatus.PARTIALLY_REFUNDED, OrderStatus.REFUNDED},
    OrderStatus.REFUNDED: set(),
}


ORDER_STATUSES = tuple(ORDER_TRANSITIONS)
REDEMPTION_STATUSES = ("RESERVED", "CONSUMED", "RELEASED")


class Cart(UUIDPk, Timestamps, Base):
    __tablename__ = "carts"
    __table_args__ = (
        Index("uq_carts_one_active_per_user", "user_id", unique=True, postgresql_where="status = 'ACTIVE'"),
        CheckConstraint(check_in("status", ("ACTIVE", "CHECKED_OUT")), name="status_valid"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    discount_code: Mapped[str | None] = mapped_column(String(40))


class CartItem(UUIDPk, Base):
    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("cart_id", "product_id"),)
    cart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    saved_for_later: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class Discount(UUIDPk, Timestamps, Base):
    """Discount codes, eligibility rules, usage restrictions and validity periods (plan §6.4)."""

    __tablename__ = "discounts"
    __table_args__ = (
        CheckConstraint("kind IN ('PERCENT','FIXED')", name="kind_valid"),
        CheckConstraint("(kind = 'PERCENT' AND value BETWEEN 1 AND 100) OR (kind = 'FIXED' AND value > 0)", name="value_valid"),
        CheckConstraint("max_redemptions IS NULL OR redemptions_count <= max_redemptions", name="redemptions_cap"),
        CheckConstraint("redemptions_count >= 0", name="redemptions_non_negative"),
        CheckConstraint("code = upper(code)", name="code_uppercase"),
        CheckConstraint(check_in("status", ("ACTIVE", "DISABLED")), name="status_valid"),
        CheckConstraint("min_subtotal_kobo >= 0", name="min_subtotal_non_negative"),
        CheckConstraint("max_discount_kobo IS NULL OR max_discount_kobo > 0", name="max_discount_positive"),
        CheckConstraint("max_redemptions IS NULL OR max_redemptions > 0", name="max_redemptions_positive"),
        CheckConstraint("per_user_limit >= 1", name="per_user_limit_positive"),
        CheckConstraint("ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at", name="validity_window"),
    )
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    value: Mapped[int] = mapped_column(BigInteger, nullable=False)
    min_subtotal_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    max_discount_kobo: Mapped[int | None] = mapped_column(BigInteger)
    max_redemptions: Mapped[int | None] = mapped_column(Integer)
    redemptions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    per_user_limit: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    starts_at: Mapped[datetime | None]
    ends_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class DiscountRedemption(UUIDPk, Base):
    __tablename__ = "discount_redemptions"
    __table_args__ = (
        CheckConstraint(check_in("status", REDEMPTION_STATUSES), name="status_valid"),
        Index("ix_discount_redemptions_usage", "discount_id", "user_id", "status"),
    )
    discount_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discounts.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="RESERVED", nullable=False)  # RESERVED|CONSUMED|RELEASED
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class Order(UUIDPk, Timestamps, Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("subtotal_kobo >= 0 AND discount_kobo >= 0 AND total_kobo >= 0", name="amounts_non_negative"),
        CheckConstraint("total_kobo = subtotal_kobo - discount_kobo", name="total_consistent"),
        CheckConstraint("currency = 'NGN'", name="currency_ngn"),
        CheckConstraint("sale_kind IN ('DIGITAL_PRODUCT', 'EXAM_SUBSCRIPTION')", name="sale_kind_valid"),
        CheckConstraint(check_in("status", ORDER_STATUSES), name="status_valid"),
        CheckConstraint("status <> 'PAID' OR paid_at IS NOT NULL", name="paid_has_timestamp"),
        CheckConstraint("(discount_id IS NULL) = (discount_kobo = 0)", name="discount_reference_consistent"),
        Index("ix_orders_pending_expiry", "expires_at", postgresql_where="status = 'PENDING_PAYMENT'"),
        Index("ix_orders_user_created", "user_id", "created_at"),
        Index("ix_orders_created_at", "created_at"),
        CheckConstraint("order_reference ~ '^PZ[A-Z0-9]{6}$'", name="reference_format"),
        Index("ix_orders_legacy_reference", "legacy_reference", postgresql_where="legacy_reference IS NOT NULL"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    sale_kind: Mapped[str] = mapped_column(String(24), nullable=False, server_default="DIGITAL_PRODUCT")
    order_reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)  # PZ + 6, e.g. PZ7K3M9Q
    # The long reference an order had before short references (0010); still searchable, never shown by default.
    legacy_reference: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), default=OrderStatus.PENDING_PAYMENT, nullable=False, index=True)
    subtotal_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    discount_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("discounts.id", ondelete="RESTRICT"))
    discount_code_snapshot: Mapped[str | None] = mapped_column(String(40))
    buyer_email_snapshot: Mapped[str] = mapped_column(String(320), nullable=False)
    buyer_name_snapshot: Mapped[str | None] = mapped_column(String(200))
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    paid_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]


class OrderItem(UUIDPk, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "product_id"),
        CheckConstraint("unit_price_kobo >= 0 AND discount_kobo >= 0 AND discount_kobo <= unit_price_kobo", name="amounts_valid"),
    )
    # (order_id, product_id) unique constraint already serves order_id lookups
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    file_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("product_files.id", ondelete="RESTRICT"))
    product_title_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    product_slug_snapshot: Mapped[str] = mapped_column(String(220), nullable=False)
    unit_price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    discount_kobo: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
