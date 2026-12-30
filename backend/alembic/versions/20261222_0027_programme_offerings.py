"""Add institution-specific programme offerings.

Revision ID: 0027
Revises: 0026
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_academic_units_id_institution_id"), "academic_units", ["id", "institution_id"])
    op.create_table(
        "academic_programme_offerings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("institution_id", UUID(as_uuid=True), sa.ForeignKey("academic_institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("programme_id", UUID(as_uuid=True), sa.ForeignKey("academic_programmes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("unit_id", UUID(as_uuid=True), nullable=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["unit_id", "institution_id"], ["academic_units.id", "academic_units.institution_id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("institution_id", "code", name=op.f("uq_academic_programme_offerings_institution_id_code")),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f("ck_academic_programme_offerings_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_programme_offerings_name_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_programme_offerings_source_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_programme_offerings_status_valid")),
    )
    op.create_index("ix_academic_programme_offerings_programme_id", "academic_programme_offerings", ["programme_id"])


def downgrade() -> None:
    op.drop_table("academic_programme_offerings")
    op.drop_constraint(op.f("uq_academic_units_id_institution_id"), "academic_units", type_="unique")
