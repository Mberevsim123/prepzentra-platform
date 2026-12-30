"""Add academic institution profiles.

Revision ID: 0024
Revises: 0023
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_institutions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("country_id", UUID(as_uuid=True), sa.ForeignKey("academic_countries.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("marketplace_institution_id", UUID(as_uuid=True), sa.ForeignKey("institutions.id", ondelete="SET NULL"), unique=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("country_id", "code", name=op.f("uq_academic_institutions_country_id_code")),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_institutions_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_institutions_name_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_institutions_source_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_institutions_status_valid")),
    )


def downgrade() -> None:
    op.drop_table("academic_institutions")
