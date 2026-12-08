"""Seed the separate editing and publishing permissions for Sprint 2.

Revision ID: 0006_content_permissions
"""

import uuid

import sqlalchemy as sa
from alembic import op

revision = "0006_content_permissions"
down_revision = "0005_catalogue_content"
branch_labels = None
depends_on = None

PERMISSIONS = ("catalogue.edit", "catalogue.publish", "content.edit", "content.publish")
GRANTS = {
    "administrator": PERMISSIONS,
    "editor": ("catalogue.edit", "content.edit"),
    "publisher": ("catalogue.publish", "content.publish"),
}


def stable_id(kind: str, name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://prepzentra.local/{kind}/{name}"))


def upgrade() -> None:
    connection = op.get_bind()
    for permission in PERMISSIONS:
        connection.execute(
            sa.text("INSERT INTO permissions (id, name) VALUES (CAST(:id AS uuid), :name) "
                    "ON CONFLICT (name) DO NOTHING"),
            {"id": stable_id("permission", permission), "name": permission},
        )
    for role, permissions in GRANTS.items():
        connection.execute(
            sa.text("INSERT INTO roles (id, name) VALUES (CAST(:id AS uuid), :name) "
                    "ON CONFLICT (name) DO NOTHING"),
            {"id": stable_id("role", role), "name": role},
        )
        for permission in permissions:
            connection.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_id) "
                    "SELECT roles.id, permissions.id FROM roles, permissions "
                    "WHERE roles.name = :role AND permissions.name = :permission "
                    "ON CONFLICT DO NOTHING"
                ),
                {"role": role, "permission": permission},
            )


def downgrade() -> None:
    # Keep roles and memberships: they might have existed before this migration or
    # been assigned since it ran. Permission links cascade when permissions go.
    connection = op.get_bind()
    connection.execute(
        sa.text("DELETE FROM permissions WHERE name IN :names").bindparams(
            sa.bindparam("names", expanding=True)
        ),
        {"names": PERMISSIONS},
    )
