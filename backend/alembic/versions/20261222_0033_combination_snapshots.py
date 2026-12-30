"""Capture approved subject-combination snapshots.

Revision ID: 0033
Revises: 0032
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "academic_combination_snapshots",
        sa.Column("combination_id", UUID(as_uuid=True), sa.ForeignKey("academic_subject_combinations.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("optional_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("schema_version >= 1", name=op.f("ck_academic_combination_snapshots_schema_version_valid")),
        sa.CheckConstraint("optional_count >= 0 AND optional_count <= 20", name=op.f("ck_academic_combination_snapshots_optional_count_valid")),
    )
    op.create_table(
        "academic_combination_snapshot_members",
        sa.Column("combination_id", UUID(as_uuid=True), sa.ForeignKey("academic_combination_snapshots.combination_id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("subject_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.CheckConstraint("role IN ('REQUIRED', 'OPTIONAL')", name=op.f("ck_academic_combination_snapshot_members_role_valid")),
        sa.CheckConstraint("length(trim(code)) > 0", name=op.f("ck_academic_combination_snapshot_members_code_not_blank")),
        sa.CheckConstraint("length(trim(name)) > 0", name=op.f("ck_academic_combination_snapshot_members_name_not_blank")),
    )
    op.execute("""
        CREATE FUNCTION protect_combination_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE current_status text;
        BEGIN
            IF TG_OP <> 'INSERT' THEN
                RAISE EXCEPTION 'combination snapshot is immutable';
            END IF;
            SELECT status INTO current_status FROM academic_subject_combinations
                WHERE id = NEW.combination_id FOR KEY SHARE;
            IF current_status IS DISTINCT FROM 'DRAFT' THEN
                RAISE EXCEPTION 'combination snapshots can only be created for a draft';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table in ("academic_combination_snapshots", "academic_combination_snapshot_members"):
        op.execute(f"CREATE TRIGGER {table}_immutable BEFORE INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION protect_combination_snapshot()")


def downgrade() -> None:
    op.drop_table("academic_combination_snapshot_members")
    op.drop_table("academic_combination_snapshots")
    op.execute("DROP FUNCTION protect_combination_snapshot()")
