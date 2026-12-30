"""Add configurable examinations for academic bodies.

Revision ID: 0020
Revises: 0019
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_examinations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("body_id", UUID(as_uuid=True), sa.ForeignKey("academic_examination_bodies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("body_id", "code", name=op.f("uq_academic_examinations_body_id_code")),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_examinations_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_examinations_name_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_examinations_status_valid")),
    )


def downgrade() -> None:
    op.drop_table("academic_examinations")
