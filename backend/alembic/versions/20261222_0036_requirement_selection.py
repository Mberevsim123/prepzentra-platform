"""Allow explicit staff selection of a single requirement version per scope.

Revision ID: 0036
Revises: 0035
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "academic_admission_requirements",
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "academic_admission_requirements", sa.Column("selected_by", UUID(as_uuid=True), nullable=True)
    )
    op.add_column(
        "academic_admission_requirements", sa.Column("selected_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_foreign_key(
        op.f("fk_academic_admission_requirements_selected_by_users"),
        "academic_admission_requirements",
        "users",
        ["selected_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        op.f("ck_academic_admission_requirements_selection_valid"),
        "academic_admission_requirements",
        "(NOT is_selected AND selected_by IS NULL AND selected_at IS NULL) OR (is_selected AND status = 'APPROVED' AND selected_by IS NOT NULL AND selected_at IS NOT NULL AND selected_by <> created_by)",
    )
    op.create_index(
        "uq_academic_requirement_selected_scope",
        "academic_admission_requirements",
        ["offering_id", "cycle", "entry_route"],
        unique=True,
        postgresql_where=sa.text("is_selected"),
    )


def downgrade() -> None:
    op.drop_index("uq_academic_requirement_selected_scope", table_name="academic_admission_requirements")
    op.drop_constraint(
        op.f("ck_academic_admission_requirements_selection_valid"),
        "academic_admission_requirements",
        type_="check",
    )
    op.drop_constraint(
        op.f("fk_academic_admission_requirements_selected_by_users"),
        "academic_admission_requirements",
        type_="foreignkey",
    )
    op.drop_column("academic_admission_requirements", "selected_at")
    op.drop_column("academic_admission_requirements", "selected_by")
    op.drop_column("academic_admission_requirements", "is_selected")
