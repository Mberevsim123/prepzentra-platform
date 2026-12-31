"""Restrict plan permissions and add independent plan review.

Revision ID: 0041
Revises: 0040
"""

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO permissions (id, code, description) VALUES (:id, :code, :description) ON CONFLICT (code) DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "code": "subscriptions.plans.manage",
            "description": "Create and review examination subscription plans",
        },
    )
    conn.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r CROSS JOIN permissions p WHERE r.name IN ('finance_officer', 'super_admin') AND p.code = 'subscriptions.plans.manage' ON CONFLICT DO NOTHING"
        )
    )
    op.drop_constraint(
        op.f("ck_exam_subscription_plans_status_draft"), "exam_subscription_plans", type_="check"
    )
    op.add_column("exam_subscription_plans", sa.Column("reviewed_by", UUID(as_uuid=True)))
    op.add_column("exam_subscription_plans", sa.Column("reviewed_at", sa.DateTime(timezone=True)))
    op.create_foreign_key(
        op.f("fk_exam_subscription_plans_reviewed_by_users"),
        "exam_subscription_plans",
        "users",
        ["reviewed_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_exam_subscription_plans_status_valid"),
        "exam_subscription_plans",
        "status IN ('DRAFT', 'APPROVED', 'ARCHIVED')",
    )
    op.create_check_constraint(
        op.f("ck_exam_subscription_plans_review_valid"),
        "exam_subscription_plans",
        "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR (status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
    )


def downgrade() -> None:
    # Deliberately refuse to discard a review or turn approved plans back into drafts.
    conn = op.get_bind()
    if conn.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM exam_subscription_plans WHERE status <> 'DRAFT')")
    ).scalar():
        raise RuntimeError("Cannot downgrade: reviewed subscription plans must be preserved.")
    op.drop_constraint(
        op.f("ck_exam_subscription_plans_review_valid"), "exam_subscription_plans", type_="check"
    )
    op.drop_constraint(
        op.f("ck_exam_subscription_plans_status_valid"), "exam_subscription_plans", type_="check"
    )
    op.drop_constraint(
        op.f("fk_exam_subscription_plans_reviewed_by_users"), "exam_subscription_plans", type_="foreignkey"
    )
    op.drop_column("exam_subscription_plans", "reviewed_at")
    op.drop_column("exam_subscription_plans", "reviewed_by")
    op.create_check_constraint(
        op.f("ck_exam_subscription_plans_status_draft"), "exam_subscription_plans", "status = 'DRAFT'"
    )
    conn.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'subscriptions.plans.manage')"
        )
    )
    conn.execute(sa.text("DELETE FROM permissions WHERE code = 'subscriptions.plans.manage'"))
