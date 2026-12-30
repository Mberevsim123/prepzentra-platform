"""Add versioned staff-only admission-rule assertions.

Revision ID: 0038
Revises: 0037
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_admission_rule_sets",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "requirement_id",
            UUID(as_uuid=True),
            sa.ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("expression", JSONB, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("requirement_id", "version", name="uq_admission_rule_set_version"),
        sa.CheckConstraint(
            "length(trim(version)) > 0", name=op.f("ck_academic_admission_rule_sets_version_not_blank")
        ),
        sa.CheckConstraint(
            "length(trim(source_reference)) > 0",
            name=op.f("ck_academic_admission_rule_sets_source_not_blank"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(expression) = 'object'",
            name=op.f("ck_academic_admission_rule_sets_expression_object"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'APPROVED', 'ARCHIVED')",
            name=op.f("ck_academic_admission_rule_sets_status_valid"),
        ),
        sa.CheckConstraint(
            "(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR (status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
            name=op.f("ck_academic_admission_rule_sets_review_valid"),
        ),
    )


def downgrade() -> None:
    op.drop_table("academic_admission_rule_sets")
