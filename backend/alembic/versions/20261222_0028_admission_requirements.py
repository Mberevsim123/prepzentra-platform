"""Add staff-only admission requirement versions.

Revision ID: 0028
Revises: 0027
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_admission_requirements",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("offering_id", UUID(as_uuid=True), sa.ForeignKey("academic_programme_offerings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("cycle", sa.String(80), nullable=False),
        sa.Column("entry_route", sa.String(80), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("summary", sa.String(4000), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("rights_reference", sa.String(240), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("offering_id", "cycle", "entry_route", "version", name="uq_admission_requirement_version"),
        sa.CheckConstraint("length(trim(cycle)) > 0", name=op.f("ck_academic_admission_requirements_cycle_not_blank")),
        sa.CheckConstraint("length(trim(entry_route)) > 0", name=op.f("ck_academic_admission_requirements_route_not_blank")),
        sa.CheckConstraint("length(trim(version)) > 0", name=op.f("ck_academic_admission_requirements_version_not_blank")),
        sa.CheckConstraint("length(trim(summary)) > 0", name=op.f("ck_academic_admission_requirements_summary_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_admission_requirements_source_not_blank")),
        sa.CheckConstraint("length(trim(rights_reference)) > 0", name=op.f("ck_academic_admission_requirements_rights_not_blank")),
        sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'ARCHIVED')", name=op.f("ck_academic_admission_requirements_status_valid")),
        sa.CheckConstraint("(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
                           "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
                           "reviewed_at IS NOT NULL AND reviewed_by <> created_by)", name=op.f("ck_academic_admission_requirements_review_valid")),
    )


def downgrade() -> None:
    op.drop_table("academic_admission_requirements")
