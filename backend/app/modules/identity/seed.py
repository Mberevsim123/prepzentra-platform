"""Idempotent RBAC seeding (used by migrations, `python -m app.cli seed` and tests)."""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.modules.identity.permissions import PERMISSIONS, ROLES


def seed_rbac(conn: Connection) -> None:
    for code, desc in PERMISSIONS.items():
        conn.execute(
            text("INSERT INTO permissions (id, code, description) VALUES (:id, :code, :d) "
                 "ON CONFLICT (code) DO UPDATE SET description = EXCLUDED.description"),
            {"id": uuid.uuid4(), "code": code, "d": desc},
        )
    for name, spec in ROLES.items():
        conn.execute(
            text("INSERT INTO roles (id, name, description, is_privileged) VALUES (:id, :n, :d, :p) "
                 "ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description, is_privileged = EXCLUDED.is_privileged"),
            {"id": uuid.uuid4(), "n": name, "d": spec["description"], "p": spec["privileged"]},
        )
        conn.execute(
            text("DELETE FROM role_permissions WHERE role_id = (SELECT id FROM roles WHERE name = :n) "
                 "AND permission_id NOT IN (SELECT id FROM permissions WHERE code = ANY(:codes))"),
            {"n": name, "codes": list(spec["permissions"])},
        )
        conn.execute(
            text("INSERT INTO role_permissions (role_id, permission_id) "
                 "SELECT r.id, p.id FROM roles r, permissions p WHERE r.name = :n AND p.code = ANY(:codes) "
                 "ON CONFLICT DO NOTHING"),
            {"n": name, "codes": list(spec["permissions"])},
        )
