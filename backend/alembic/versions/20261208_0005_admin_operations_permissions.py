"""Admin operations: new permissions and role grants (seed is idempotent).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-08
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

NEW_PERMISSIONS = ("receipts.manage", "orders.manage", "entitlements.read", "users.security", "privacy.manage",
                   "notifications.read", "admin.access")


def upgrade() -> None:
    from app.modules.identity.seed import seed_rbac

    seed_rbac(op.get_bind())


def downgrade() -> None:
    conn, codes = op.get_bind(), list(NEW_PERMISSIONS)
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = ANY(:codes))"), {"codes": codes})
    conn.execute(sa.text("DELETE FROM permissions WHERE code = ANY(:codes)"), {"codes": codes})
