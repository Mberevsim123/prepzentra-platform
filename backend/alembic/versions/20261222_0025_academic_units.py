"""Add academic units for institution profiles.

Revision ID: 0025
Revises: 0024
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_units",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("institution_id", UUID(as_uuid=True), sa.ForeignKey("academic_institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unit_type", sa.String(80), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("institution_id", "code", name=op.f("uq_academic_units_institution_id_code")),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_units_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_units_name_not_blank")),
        sa.CheckConstraint("length(trim(unit_type)) > 0", name=op.f("ck_academic_units_type_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_units_source_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_units_status_valid")),
    )


def downgrade() -> None:
    op.drop_table("academic_units")
