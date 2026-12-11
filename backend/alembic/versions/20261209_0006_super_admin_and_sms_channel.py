"""Super administrator role; SMS as a notification channel.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-09
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.modules.identity.seed import seed_rbac

    op.drop_constraint(op.f('ck_notifications_channel_valid'), 'notifications', type_='check')
    op.create_check_constraint(op.f('ck_notifications_channel_valid'), 'notifications', "channel IN ('email', 'sms')")
    seed_rbac(op.get_bind())  # adds the super_admin role with every permission


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM notifications WHERE channel = 'sms'"))
    op.drop_constraint(op.f('ck_notifications_channel_valid'), 'notifications', type_='check')
    op.create_check_constraint(op.f('ck_notifications_channel_valid'), 'notifications', "channel IN ('email')")
    for stmt in ("DELETE FROM user_roles WHERE role_id IN (SELECT id FROM roles WHERE name = 'super_admin')",
                 "DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE name = 'super_admin')",
                 "DELETE FROM roles WHERE name = 'super_admin'"):
        conn.execute(sa.text(stmt))
