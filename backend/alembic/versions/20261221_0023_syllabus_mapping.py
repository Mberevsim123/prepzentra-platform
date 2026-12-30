"""Add staff-only syllabus versions and topic mappings.

Revision ID: 0023
Revises: 0022
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_syllabus_versions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("examination_id", UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("rights_reference", sa.String(240), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["examination_id", "subject_id"],
                                ["academic_examination_subjects.examination_id", "academic_examination_subjects.subject_id"],
                                ondelete="RESTRICT"),
        sa.UniqueConstraint("examination_id", "subject_id", "version",
                            name=op.f("uq_academic_syllabus_versions_examination_id_subject_id_version")),
        sa.CheckConstraint("length(trim(version)) > 0", name=op.f("ck_academic_syllabus_versions_version_not_blank")),
        sa.CheckConstraint("length(trim(source_reference)) > 0", name=op.f("ck_academic_syllabus_versions_source_not_blank")),
        sa.CheckConstraint("length(trim(rights_reference)) > 0", name=op.f("ck_academic_syllabus_versions_rights_not_blank")),
        sa.CheckConstraint("status IN ('DRAFT', 'APPROVED', 'ARCHIVED')", name=op.f("ck_academic_syllabus_versions_status_valid")),
        sa.CheckConstraint("(status = 'DRAFT' AND reviewed_by IS NULL AND reviewed_at IS NULL) OR "
                           "(status IN ('APPROVED', 'ARCHIVED') AND reviewed_by IS NOT NULL AND "
                           "reviewed_at IS NOT NULL AND reviewed_by <> created_by)",
                           name=op.f("ck_academic_syllabus_versions_review_valid")),
    )
    op.create_table(
        "academic_syllabus_topics",
        sa.Column("syllabus_id", UUID(as_uuid=True), sa.ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("topic_id", UUID(as_uuid=True), sa.ForeignKey("academic_topics.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_academic_syllabus_topics_topic_syllabus", "academic_syllabus_topics", ["topic_id", "syllabus_id"])


def downgrade() -> None:
    op.drop_table("academic_syllabus_topics")
    op.drop_table("academic_syllabus_versions")
