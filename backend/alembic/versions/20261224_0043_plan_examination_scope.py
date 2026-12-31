"""Add configurable examination scope to draft subscription plans.

Revision ID: 0043
Revises: 0042
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "exam_subscription_plans",
        sa.Column("scope_kind", sa.String(16), nullable=False, server_default="ALL"),
    )
    op.create_check_constraint(
        op.f("ck_exam_subscription_plans_scope_kind_valid"),
        "exam_subscription_plans",
        "scope_kind IN ('ALL', 'SELECTED')",
    )
    op.create_table(
        "exam_subscription_plan_examinations",
        sa.Column(
            "plan_id",
            UUID(as_uuid=True),
            sa.ForeignKey("exam_subscription_plans.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "examination_id",
            UUID(as_uuid=True),
            sa.ForeignKey("academic_examinations.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
    )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM exam_subscription_plans WHERE scope_kind <> 'ALL') OR EXISTS (SELECT 1 FROM exam_subscription_plan_examinations)"
        )
    ).scalar():
        raise RuntimeError("Cannot discard configured examination scopes.")
    op.drop_table("exam_subscription_plan_examinations")
    op.drop_constraint(
        op.f("ck_exam_subscription_plans_scope_kind_valid"), "exam_subscription_plans", type_="check"
    )
    op.drop_column("exam_subscription_plans", "scope_kind")
