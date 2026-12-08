"""Consent ledger and support-request data access."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, select

from app.core.repository import Repository
from app.modules.operations.models import ConsentRecord, SupportRequest


class ConsentRepository(Repository[ConsentRecord]):
    model = ConsentRecord

    def latest(self, user_id: uuid.UUID) -> list[ConsentRecord]:
        """Current state per purpose in one indexed query (DISTINCT ON), not the whole history."""
        return self.all(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                        .distinct(ConsentRecord.purpose)
                        .order_by(ConsentRecord.purpose, ConsentRecord.created_at.desc()))

    def history(self, user_id: uuid.UUID) -> list[ConsentRecord]:
        return self.all(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                        .order_by(ConsentRecord.created_at))


class SupportRepository(Repository[SupportRequest]):
    model = SupportRequest

    def recent_for_user(self, user_id: uuid.UUID, limit: int = 100) -> list[SupportRequest]:
        return self.all(select(SupportRequest).where(SupportRequest.user_id == user_id)
                        .order_by(SupportRequest.created_at.desc()).limit(limit))

    def admin_stmt(self, status: str | None) -> Select:
        stmt = select(SupportRequest)
        if status:
            stmt = stmt.where(SupportRequest.status == status)
        return stmt.order_by(SupportRequest.created_at.desc())
