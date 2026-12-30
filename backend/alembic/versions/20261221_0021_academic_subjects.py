"""Add reusable subjects and examination associations.

Revision ID: 0021
Revises: 0020
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_subjects",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_subjects_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_subjects_name_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_subjects_status_valid")),
    )
    op.create_table(
        "academic_examination_subjects",
        sa.Column("examination_id", UUID(as_uuid=True), sa.ForeignKey("academic_examinations.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("subject_id", UUID(as_uuid=True), sa.ForeignKey("academic_subjects.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_examination_subjects_status_valid")),
    )
    op.create_index("ix_academic_examination_subjects_subject_exam", "academic_examination_subjects", ["subject_id", "examination_id"])


def downgrade() -> None:
    op.drop_table("academic_examination_subjects")
    op.drop_table("academic_subjects")
