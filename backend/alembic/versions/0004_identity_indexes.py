"""Enforce normalized email uniqueness and index reverse lookups.

Existing normalized-email duplicates must be resolved before applying this migration.
"""

import sqlalchemy as sa

from alembic import op

revision = "0004_identity_indexes"
down_revision = "0003_mfa_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ux_users_email_normalized", "users", [sa.text("lower(btrim(email))")], unique=True
    )
    op.create_index("ix_user_roles_role_id", "user_roles", ["role_id"])
    op.create_index("ix_role_permissions_permission_id", "role_permissions", ["permission_id"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_events_created_at", table_name="audit_events")
    op.drop_index("ix_role_permissions_permission_id", table_name="role_permissions")
    op.drop_index("ix_user_roles_role_id", table_name="user_roles")
    op.drop_index("ux_users_email_normalized", table_name="users")
