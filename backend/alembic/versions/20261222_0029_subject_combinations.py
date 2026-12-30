"""Add reviewed structured subject combinations.

Revision ID: 0029
Revises: 0028
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_subject_combinations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("requirement_id", UUID(as_uuid=True), sa.ForeignKey("academic_admission_requirements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("optional_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("requirement_id", "code", name="uq_subject_combination_requirement_code"),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_subject_combinations_code_format")),
        sa.CheckConstraint("optional_count >= 0 AND optional_count <= 20", name=op.f("ck_academic_subject_combinations_optional_count_valid")),
        sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'ARCHIVED')", name=op.f("ck_academic_subject_combinations_status_valid")),
        sa.CheckConstraint("(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
                           "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
                           "reviewed_at IS NOT NULL AND reviewed_by <> created_by)", name=op.f("ck_academic_subject_combinations_review_valid")),
    )
    op.create_table(
        "academic_subject_combination_members",
        sa.Column("combination_id", UUID(as_uuid=True), sa.ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("subject_id", UUID(as_uuid=True), sa.ForeignKey("academic_subjects.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.CheckConstraint("role IN ('REQUIRED', 'OPTIONAL')", name=op.f("ck_academic_subject_combination_members_role_valid")),
    )
    op.create_index("ix_subject_combination_members_subject", "academic_subject_combination_members", ["subject_id"])


def downgrade() -> None:
    op.drop_table("academic_subject_combination_members")
    op.drop_table("academic_subject_combinations")
