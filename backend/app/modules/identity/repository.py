"""Identity data access."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import Select, delete, or_, select, update
from sqlalchemy.orm import joinedload

from app.core.repository import Repository
from app.core.text import contains_pattern
from app.modules.identity.models import (
    MfaFactor,
    MfaRecoveryCode,
    ResetToken,
    Role,
    User,
    UserRole,
    VerificationToken,
)
from app.modules.identity.models import Session as UserSession


class UserRepository(Repository[User]):
    model = User

    async def by_email(self, email: str) -> User | None:
        return await self.db.scalar(select(User).where(User.email == email))

    def search_stmt(self, *, q: str | None, role: str | None, status: str | None) -> Select:
        stmt = select(User)
        if q:
            like = contains_pattern(q.lower())
            stmt = stmt.where(or_(User.email.ilike(like, escape="\\"), User.full_name.ilike(like, escape="\\")))
        if status:
            stmt = stmt.where(User.status == status)
        if role:
            stmt = stmt.where(User.roles.any(Role.name == role))
        return stmt

    async def increment_failed_logins(self, user_id: uuid.UUID) -> int:
        """Atomic counter (no lost updates under concurrent guessing)."""
        return (await self.db.execute(
            update(User).where(User.id == user_id)
            .values(failed_login_count=User.failed_login_count + 1)
            .returning(User.failed_login_count)
            .execution_options(synchronize_session=False)
        )).scalar_one()

    async def lock(self, user_id: uuid.UUID, until: datetime) -> None:
        await self.db.execute(update(User).where(User.id == user_id).values(locked_until=until, failed_login_count=0)
                        .execution_options(synchronize_session=False))


class RoleRepository(Repository[Role]):
    model = Role

    async def by_name(self, name: str) -> Role | None:
        return await self.db.scalar(select(Role).where(Role.name == name))

    async def all_ordered(self) -> list[Role]:
        return await self.all(select(Role).order_by(Role.name))

    async def link(self, user_id: uuid.UUID, role_id: uuid.UUID) -> UserRole | None:
        return await self.db.get(UserRole, (user_id, role_id))

    def add_link(self, user_id: uuid.UUID, role_id: uuid.UUID, assigned_by: uuid.UUID | None = None) -> None:
        self.db.add(UserRole(user_id=user_id, role_id=role_id, assigned_by=assigned_by))

    async def has_members(self, role_id: uuid.UUID) -> bool:
        return await self.db.scalar(select(UserRole.user_id).where(UserRole.role_id == role_id).limit(1)) is not None


class SessionRepository(Repository[UserSession]):
    model = UserSession

    async def by_token_hash(self, token_hash: str) -> UserSession | None:
        return await self.db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))

    async def with_user(self, token_hash: str) -> tuple[UserSession, User] | None:
        """Session, user, roles and permissions in one query: this runs on every signed-in request."""
        row = (await self.db.execute(
            select(UserSession, User).join(User, User.id == UserSession.user_id)
            .where(UserSession.token_hash == token_hash)
            .options(joinedload(User.roles).joinedload(Role.permissions)))).unique().one_or_none()
        return (row[0], row[1]) if row else None

    async def unrevoked_for_user(self, user_id: uuid.UUID) -> list[UserSession]:
        return await self.all(select(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
                        .order_by(UserSession.created_at.desc()))

    async def revoke_all(self, user_id: uuid.UUID, reason: str, now: datetime, except_id: uuid.UUID | None = None) -> int:
        stmt = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        if except_id:
            stmt = stmt.where(UserSession.id != except_id)
        return (await self.db.execute(stmt.values(revoked_at=now, revoke_reason=reason))).rowcount or 0

    async def purge_expired(self, cutoff: datetime) -> int:
        return (await self.db.execute(delete(UserSession).where(UserSession.expires_at < cutoff))).rowcount or 0


class OneTimeTokenRepository:
    """Verification and password-reset tokens (stored as keyed hashes only)."""

    def __init__(self, db, model: type[VerificationToken] | type[ResetToken]) -> None:  # type: ignore[no-untyped-def]
        self.db, self.model = db, model

    def add(self, user_id: uuid.UUID, token_hash: str, expires_at: datetime) -> None:
        self.db.add(self.model(user_id=user_id, token_hash=token_hash, expires_at=expires_at))

    async def by_hash_for_update(self, token_hash: str):  # type: ignore[no-untyped-def]
        return await self.db.scalar(select(self.model).where(self.model.token_hash == token_hash).with_for_update())

    async def invalidate_open(self, user_id: uuid.UUID, now: datetime) -> None:
        await self.db.execute(update(self.model).where(self.model.user_id == user_id, self.model.used_at.is_(None))
                        .values(used_at=now))

    async def purge_expired(self, cutoff: datetime) -> int:
        return (await self.db.execute(delete(self.model).where(self.model.expires_at < cutoff))).rowcount or 0


class MfaRepository(Repository[MfaFactor]):
    model = MfaFactor

    async def factor(self, user_id: uuid.UUID, *, confirmed_only: bool = False, lock: bool = False) -> MfaFactor | None:
        stmt = select(MfaFactor).where(MfaFactor.user_id == user_id)
        if confirmed_only:
            stmt = stmt.where(MfaFactor.confirmed_at.is_not(None))
        if lock:
            stmt = stmt.with_for_update()
        return await self.db.scalar(stmt)

    async def enabled_user_ids(self, user_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
        ids = set(user_ids)
        if not ids:
            return set()
        return set(await self.db.scalars(select(MfaFactor.user_id).where(MfaFactor.user_id.in_(ids),
                                                                     MfaFactor.confirmed_at.is_not(None))))

    async def replace_recovery_codes(self, user_id: uuid.UUID, code_hashes: list[str]) -> None:
        await self.db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id))
        self.db.add_all([MfaRecoveryCode(user_id=user_id, code_hash=h) for h in code_hashes])

    async def delete_for_user(self, user_id: uuid.UUID) -> None:
        await self.db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user_id))
        await self.db.execute(delete(MfaFactor).where(MfaFactor.user_id == user_id))

    async def unused_recovery_code_for_update(self, user_id: uuid.UUID, code_hash: str) -> MfaRecoveryCode | None:
        return await self.db.scalar(select(MfaRecoveryCode).where(
            MfaRecoveryCode.user_id == user_id, MfaRecoveryCode.code_hash == code_hash,
            MfaRecoveryCode.used_at.is_(None)).with_for_update())
