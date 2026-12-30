from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk


class ExamSubscriptionPlan(UUIDPk, Timestamps, Base):
    """Immutable offer terms; review does not grant access or enable purchase."""

    __tablename__ = "exam_subscription_plans"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint("price_kobo BETWEEN 1 AND 1000000000", name="price_valid"),
        CheckConstraint("duration_days BETWEEN 1 AND 3650", name="duration_valid"),
        CheckConstraint("currency = 'NGN'", name="currency_ngn"),
        CheckConstraint("scope_kind IN ('ALL', 'SELECTED')", name="scope_kind_valid"),
        CheckConstraint("status IN ('DRAFT', 'APPROVED', 'ARCHIVED')", name="status_valid"),
        CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL AND NOT owner_approved) OR "
            "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
            "reviewed_at IS NOT NULL AND (reviewed_by <> created_by) <> owner_approved)",
            name="review_valid",
        ),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    scope_kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ALL")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="NGN")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="DRAFT")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reviewed_at: Mapped[datetime | None] = mapped_column()
    owner_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false"), nullable=False
    )  # the super admin approved a record they created


class ExamSubscriptionPlanExamination(Base):
    __tablename__ = "exam_subscription_plan_examinations"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("exam_subscription_plans.id", ondelete="RESTRICT"), primary_key=True
    )
    examination_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_examinations.id", ondelete="RESTRICT"), primary_key=True
    )
