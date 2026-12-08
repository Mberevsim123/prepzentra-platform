"""Offline administrator bootstrap. Run only by an authorized operator."""

import argparse

from app.core.database import SessionLocal
from app.modules.identity import repository as repo
from app.modules.identity.models import (
    AuditEvent,
    Permission,
    Role,
    RolePermission,
    UserRole,
)
from app.modules.identity.service import now


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Grant the first administrator role to an MFA-enrolled user"
    )
    parser.add_argument("email")
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        user = repo.user_by_email(db, args.email.strip().lower(), lock=True)
        if not user or not user.verified_at or user.status != "active":
            raise SystemExit("A verified active user is required")
        mfa = repo.mfa_by_user(db, user.id)
        if not mfa or not mfa.enabled_at:
            raise SystemExit("The user must enroll in MFA first")
        # Bootstrap is only possible before the first administrator exists.
        role = repo.role_by_name(db, "administrator")
        if role and repo.role_has_users(db, role.id):
            raise SystemExit("An administrator already exists; use the role management API")
        if not role:
            role = Role(name="administrator")
            repo.add(db, role)
            repo.flush(db)
        permission = repo.permission_by_name(db, "identity.manage_roles")
        if not permission:
            permission = Permission(name="identity.manage_roles")
            repo.add(db, permission)
            repo.flush(db)
        if not repo.role_permission(db, role.id, permission.id):
            repo.add(db, RolePermission(role_id=role.id, permission_id=permission.id))
        repo.add(db, UserRole(user_id=user.id, role_id=role.id))
        repo.revoke_user_sessions(db, user.id, now())
        repo.add(
            db,
            AuditEvent(
                actor_id=user.id,
                action="offline_administrator_bootstrap",
                target=str(user.id),
                outcome="success",
                request_id="offline-bootstrap",
            ),
        )
    print("Administrator role granted; existing sessions revoked.")


if __name__ == "__main__":
    main()
