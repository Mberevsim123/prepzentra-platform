"""Allow selection of one examination-link version per combination and exam.

Revision ID: 0037
Revises: 0036
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "academic_combination_examinations",
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("academic_combination_examinations", sa.Column("selected_by", UUID(as_uuid=True)))
    op.add_column("academic_combination_examinations", sa.Column("selected_at", sa.DateTime(timezone=True)))
    op.create_foreign_key(
        op.f("fk_academic_combination_examinations_selected_by_users"),
        "academic_combination_examinations",
        "users",
        ["selected_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_academic_combination_examinations_selection_valid"),
        "academic_combination_examinations",
        "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR (is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL AND selected_by <> created_by)",
    )
    op.create_index(
        "uq_academic_combination_exam_selected_scope",
        "academic_combination_examinations",
        ["combination_id", "examination_id"],
        unique=True,
        postgresql_where=sa.text("is_selected"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_academic_combination_exam_selected_scope", table_name="academic_combination_examinations"
    )
    op.drop_constraint(
        op.f("ck_academic_combination_examinations_selection_valid"),
        "academic_combination_examinations",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_academic_combination_examinations_selected_by_users"),
        "academic_combination_examinations",
        type_="foreignkey",
    )
    op.drop_column("academic_combination_examinations", "selected_at")
    op.drop_column("academic_combination_examinations", "selected_by")
    op.drop_column("academic_combination_examinations", "is_selected")
