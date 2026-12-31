"""Add topics and subtopics.

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, parent, parent_table in (("academic_topics", "subject_id", "academic_subjects"),
                                        ("academic_subtopics", "topic_id", "academic_topics")):
        op.create_table(
            table,
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column(parent, UUID(as_uuid=True), sa.ForeignKey(f"{parent_table}.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("code", sa.String(40), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(parent, "code", name=op.f(f"uq_{table}_{parent}_code")),
            sa.CheckConstraint("code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'", name=op.f(f"ck_{table}_code_format")),
            sa.CheckConstraint("length(trim(name)) > 0", name=op.f(f"ck_{table}_name_not_blank")),
            sa.CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name=op.f(f"ck_{table}_status_valid")),
        )


def downgrade() -> None:
    op.drop_table("academic_subtopics")
    op.drop_table("academic_topics")
