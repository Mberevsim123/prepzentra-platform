"""Add staff-only draft examination subscription plans.

Revision ID: 0040
Revises: 0039
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_subscription_plans",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("price_kobo", sa.BigInteger(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="NGN"),
        sa.Column("status", sa.String(16), nullable=False, server_default="DRAFT"),
        sa.Column(
            "created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_exam_subscription_plans_name_not_blank")),
        sa.CheckConstraint(
            "price_kobo BETWEEN 1 AND 1000000000", name=op.f("ck_exam_subscription_plans_price_valid")
        ),
        sa.CheckConstraint(
            "duration_days BETWEEN 1 AND 3650", name=op.f("ck_exam_subscription_plans_duration_valid")
        ),
        sa.CheckConstraint("currency = 'NGN'", name=op.f("ck_exam_subscription_plans_currency_ngn")),
        sa.CheckConstraint("status = 'DRAFT'", name=op.f("ck_exam_subscription_plans_status_draft")),
    )


def downgrade() -> None:
    op.drop_table("exam_subscription_plans")
