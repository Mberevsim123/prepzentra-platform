"""Add optional subtopic mappings to syllabus versions.

Revision ID: 0031
Revises: 0023
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0031"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_academic_subtopics_id_topic_id"), "academic_subtopics", ["id", "topic_id"])
    op.create_table(
        "academic_syllabus_subtopics",
        sa.Column("syllabus_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("subtopic_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("topic_id", UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["syllabus_id", "topic_id"],
                                ["academic_syllabus_topics.syllabus_id", "academic_syllabus_topics.topic_id"],
                                ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subtopic_id", "topic_id"],
                                ["academic_subtopics.id", "academic_subtopics.topic_id"], ondelete="RESTRICT"),
    )
    op.create_index("ix_syllabus_subtopics_topic_syllabus", "academic_syllabus_subtopics", ["topic_id", "syllabus_id"])


def downgrade() -> None:
    op.drop_table("academic_syllabus_subtopics")
    op.drop_constraint(op.f("uq_academic_subtopics_id_topic_id"), "academic_subtopics", type_="unique")
