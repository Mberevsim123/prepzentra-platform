"""Consent ledger and support-request data access."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select, update

from app.core.repository import Repository
from app.modules.operations.models import ConsentRecord, SupportRequest


class ConsentRepository(Repository[ConsentRecord]):
    model = ConsentRecord

    async def latest(self, user_id: uuid.UUID) -> list[ConsentRecord]:
        """Current state per purpose in one indexed query (DISTINCT ON), not the whole history."""
        return await self.all(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                        .distinct(ConsentRecord.purpose)
                        .order_by(ConsentRecord.purpose, ConsentRecord.created_at.desc()))

    async def history(self, user_id: uuid.UUID) -> list[ConsentRecord]:
        return await self.all(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                        .order_by(ConsentRecord.created_at))


class SupportRepository(Repository[SupportRequest]):
    model = SupportRequest

    async def recent_for_user(self, user_id: uuid.UUID, limit: int = 100) -> list[SupportRequest]:
        return await self.all(select(SupportRequest).where(SupportRequest.user_id == user_id)
                        .order_by(SupportRequest.created_at.desc()).limit(limit))

    def admin_stmt(self, *, status: str | None, category: str | None = None, assigned_to: uuid.UUID | None = None,
                   user_id: uuid.UUID | None = None) -> Select:
        stmt = select(SupportRequest)
        for col, value in ((SupportRequest.status, status), (SupportRequest.category, category),
                           (SupportRequest.assigned_to, assigned_to), (SupportRequest.user_id, user_id)):
            if value is not None:
                stmt = stmt.where(col == value)
        return stmt.order_by(SupportRequest.created_at.desc())

    async def open_count(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(SupportRequest)
                              .where(SupportRequest.status.in_(("OPEN", "IN_PROGRESS")))) or 0

    async def erase_for_user(self, user_id: uuid.UUID) -> int:
        # ORM-level UPDATE: the placeholder goes through EncryptedString like any other message.
        return (await self.db.execute(update(SupportRequest).where(SupportRequest.user_id == user_id)
                               .values(subject="[erased]", message="[erased]"))).rowcount or 0
