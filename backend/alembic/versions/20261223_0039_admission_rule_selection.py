"""Select at most one reviewed admission rule per requirement.

Revision ID: 0039
Revises: 0038
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "academic_admission_rule_sets",
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("academic_admission_rule_sets", sa.Column("selected_by", UUID(as_uuid=True)))
    op.add_column("academic_admission_rule_sets", sa.Column("selected_at", sa.DateTime(timezone=True)))
    op.create_foreign_key(
        op.f("fk_academic_admission_rule_sets_selected_by_users"),
        "academic_admission_rule_sets",
        "users",
        ["selected_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_academic_admission_rule_sets_selection_valid"),
        "academic_admission_rule_sets",
        "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR (is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL AND selected_by <> created_by)",
    )
    op.create_index(
        "uq_academic_rule_set_selected_requirement",
        "academic_admission_rule_sets",
        ["requirement_id"],
        unique=True,
        postgresql_where=sa.text("is_selected"),
    )


def downgrade() -> None:
    op.drop_index("uq_academic_rule_set_selected_requirement", table_name="academic_admission_rule_sets")
    op.drop_constraint(
        op.f("ck_academic_admission_rule_sets_selection_valid"), "academic_admission_rule_sets", type_="check"
    )
    op.drop_constraint(
        op.f("fk_academic_admission_rule_sets_selected_by_users"),
        "academic_admission_rule_sets",
        type_="foreignkey",
    )
    op.drop_column("academic_admission_rule_sets", "selected_at")
    op.drop_column("academic_admission_rule_sets", "selected_by")
    op.drop_column("academic_admission_rule_sets", "is_selected")
