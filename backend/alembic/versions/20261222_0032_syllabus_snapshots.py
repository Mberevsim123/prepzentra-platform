"""Capture approved syllabus classification snapshots.

Revision ID: 0032
Revises: 0031
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_syllabus_snapshots",
        sa.Column("syllabus_id", UUID(as_uuid=True), sa.ForeignKey("academic_syllabus_versions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("schema_version >= 1", name=op.f("ck_academic_syllabus_snapshots_schema_version_valid")),
    )
    op.create_table(
        "academic_syllabus_snapshot_topics",
        sa.Column("syllabus_id", UUID(as_uuid=True), sa.ForeignKey("academic_syllabus_snapshots.syllabus_id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("topic_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.CheckConstraint("length(trim(code)) > 0", name=op.f("ck_academic_syllabus_snapshot_topics_code_not_blank")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_syllabus_snapshot_topics_name_not_blank")),
    )
    op.create_table(
        "academic_syllabus_snapshot_subtopics",
        sa.Column("syllabus_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("subtopic_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("topic_id", UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.ForeignKeyConstraint(["syllabus_id", "topic_id"],
                                ["academic_syllabus_snapshot_topics.syllabus_id", "academic_syllabus_snapshot_topics.topic_id"],
                                ondelete="RESTRICT"),
        sa.CheckConstraint("length(trim(code)) > 0", name=op.f("ck_academic_syllabus_snapshot_subtopics_code_not_blank")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_syllabus_snapshot_subtopics_name_not_blank")),
    )
    op.create_index("ix_syllabus_snapshot_subtopics_topic", "academic_syllabus_snapshot_subtopics", ["syllabus_id", "topic_id"])
    op.execute("""
        CREATE FUNCTION protect_syllabus_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_status text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                RAISE EXCEPTION 'syllabus snapshot is immutable';
            END IF;
            SELECT status INTO current_status FROM academic_syllabus_versions
                WHERE id = NEW.syllabus_id FOR KEY SHARE;
            IF current_status IS DISTINCT FROM 'DRAFT' THEN
                RAISE EXCEPTION 'syllabus snapshots can only be created for a draft';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table in ("academic_syllabus_snapshots", "academic_syllabus_snapshot_topics", "academic_syllabus_snapshot_subtopics"):
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION protect_syllabus_snapshot()")


def downgrade() -> None:
    op.drop_table("academic_syllabus_snapshot_subtopics")
    op.drop_table("academic_syllabus_snapshot_topics")
    op.drop_table("academic_syllabus_snapshots")
    op.execute("DROP FUNCTION protect_syllabus_snapshot()")
