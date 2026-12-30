"""Add academic countries, examination bodies and their jurisdictions.

Revision ID: 0019
Revises: 0018
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_countries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(2), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z]{2}$'", name=op.f("ck_academic_countries_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_countries_name_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_countries_status_valid")),
    )
    op.create_table(
        "academic_examination_bodies",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'",
                           name=op.f("ck_academic_examination_bodies_code_format")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_examination_bodies_name_not_blank")),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_examination_bodies_status_valid")),
    )
    op.create_table(
        "academic_body_countries",
        sa.Column("body_id", UUID(as_uuid=True), sa.ForeignKey("academic_examination_bodies.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("country_id", UUID(as_uuid=True), sa.ForeignKey("academic_countries.id", ondelete="RESTRICT"),
                  primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f("ck_academic_body_countries_status_valid")),
    )
    op.create_index("ix_academic_body_countries_country_body", "academic_body_countries", ["country_id", "body_id"])


def downgrade() -> None:
    op.drop_table("academic_body_countries")
    op.drop_table("academic_examination_bodies")
    op.drop_table("academic_countries")
