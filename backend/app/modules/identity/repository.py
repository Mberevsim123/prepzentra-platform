"""Identity persistence and query operations; transaction boundaries belong to services."""

from sqlalchemy import func, select, update

from app.modules.identity.models import (
    MFASecret,
    Permission,
    Role,
    RolePermission,
    Session,
    User,
    UserRole,
)


def add(db, entity):
    db.add(entity)


def flush(db):
    db.flush()


def commit(db):
    db.commit()


def rollback(db):
    db.rollback()


def delete(db, entity):
    db.delete(entity)


def user_by_email(db, email, *, lock=False):
    query = select(User).where(func.lower(func.btrim(User.email)) == email)
    return db.scalar(query.with_for_update() if lock else query)


def user_by_id(db, user_id, *, lock=False):
    if lock:
        return db.scalar(select(User).where(User.id == user_id).with_for_update())
    return db.get(User, user_id)


def session_by_hash(db, token_hash):
    return db.scalar(select(Session).where(Session.token_hash == token_hash))


def revoke_session_by_hash(db, token_hash, timestamp):
    db.execute(update(Session).where(Session.token_hash == token_hash).values(revoked_at=timestamp))


def revoke_user_sessions(db, user_id, timestamp):
    db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=timestamp)
    )


def invalidate_tokens(db, kind, user_id, timestamp):
    db.execute(
        update(kind)
        .where(kind.user_id == user_id, kind.used_at.is_(None))
        .values(used_at=timestamp)
    )


def token_by_hash_for_update(db, kind, token_hash):
    return db.scalar(select(kind).where(kind.token_hash == token_hash).with_for_update())


def mfa_by_user(db, user_id, *, lock=False):
    if lock:
        return db.scalar(select(MFASecret).where(MFASecret.user_id == user_id).with_for_update())
    return db.get(MFASecret, user_id)


def is_privileged(db, user_id):
    query = (
        select(UserRole.user_id)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user_id, Role.name != "customer")
        .limit(1)
    )
    return db.scalar(query) is not None


def role_by_name(db, name):
    return db.scalar(select(Role).where(Role.name == name))


def user_role(db, user_id, role_id):
    return db.get(UserRole, (user_id, role_id))


def has_permission(db, user_id, permission):
    query = (
        select(Permission.id)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id, Permission.name == permission)
    )
    return db.scalar(query.limit(1)) is not None


def permission_by_name(db, name):
    return db.scalar(select(Permission).where(Permission.name == name))


def role_has_users(db, role_id):
    return (
        db.scalar(select(UserRole.user_id).where(UserRole.role_id == role_id).limit(1)) is not None
    )


def role_permission(db, role_id, permission_id):
    return db.get(RolePermission, (role_id, permission_id))
