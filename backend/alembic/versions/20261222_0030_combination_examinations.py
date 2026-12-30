"""Add reviewed examination links for subject combinations.

Revision ID: 0030
Revises: 0029
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_combination_examinations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("combination_id", UUID(as_uuid=True), sa.ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("examination_id", UUID(as_uuid=True), sa.ForeignKey("academic_examinations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("rights_reference", sa.String(240), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("combination_id", "examination_id", "version", name="uq_combination_examination_version"),
        sa.CheckConstraint("length(trim(version)) > 0", name=op.f("ck_academic_combination_examinations_version_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_combination_examinations_source_not_blank")),
        sa.CheckConstraint("length(trim(rights_reference)) > 0", name=op.f("ck_academic_combination_examinations_rights_not_blank")),
        sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'ARCHIVED')", name=op.f("ck_academic_combination_examinations_status_valid")),
        sa.CheckConstraint("(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
                           "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
                           "reviewed_at IS NOT NULL AND reviewed_by <> created_by)", name=op.f("ck_academic_combination_examinations_review_valid")),
    )
    op.create_index("ix_academic_combination_examinations_exam", "academic_combination_examinations", ["examination_id"])


def downgrade() -> None:
    op.drop_table("academic_combination_examinations")
