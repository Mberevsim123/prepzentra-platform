"""Add MFA secrets and security audit records."""

import sqlalchemy as sa
from alembic import op

revision = "0003_mfa_audit"
down_revision = "0002_user_profile_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("csrf_hash", sa.String(64), nullable=True))
    # Invalidate pre-existing sessions; no usable CSRF token exists for them.
    op.execute("DELETE FROM sessions")
    op.alter_column("sessions", "csrf_hash", nullable=False)
    op.create_table(
        "mfa_secrets",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("encrypted_secret", sa.String(512), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True)),
        sa.Column("last_counter", sa.Integer()),
    )
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(128), nullable=False),
        sa.Column("target", sa.String(128), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_audit_events_actor_id", "audit_events", ["actor_id"])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("mfa_secrets")
    op.drop_column("sessions", "csrf_hash")
