"""Notification data access."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.repository import Repository
from app.modules.notifications.models import Notification


class NotificationRepository(Repository[Notification]):
    model = Notification

    async def ensure(self, values: dict[str, Any]) -> None:
        """Insert once per dedupe_key; concurrent consumers converge on the same row."""
        # Core INSERT binds through the column's EncryptedString TypeDecorator, so `recipient` is encrypted here too.
        await self.db.execute(insert(Notification).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"]))

    async def by_dedupe_key_for_update(self, dedupe_key: str) -> Notification | None:
        return await self.db.scalar(select(Notification).where(Notification.dedupe_key == dedupe_key).with_for_update()
                              .execution_options(populate_existing=True))

    async def by_provider_message_for_update(self, provider_message_id: str) -> Notification | None:
        return await self.db.scalar(select(Notification).where(Notification.provider_message_id == provider_message_id)
                              .with_for_update())

    async def for_user(self, user_id: uuid.UUID) -> list[Notification]:
        return await self.all(select(Notification).where(Notification.user_id == user_id))

    def stmt(self, *, user_id: uuid.UUID | None, status: str | None, template: str | None) -> Select:
        stmt = select(Notification)
        for col, value in ((Notification.user_id, user_id), (Notification.status, status),
                           (Notification.template, template)):
            if value is not None:
                stmt = stmt.where(col == value)
        return stmt.order_by(Notification.created_at.desc())

    async def failed_count(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(Notification).where(
            Notification.status.in_(("FAILED", "BOUNCED", "COMPLAINED")))) or 0

    async def erase_recipient(self, user_id: uuid.UUID, placeholder: str) -> int:
        # ORM-level UPDATE so the placeholder is encrypted like every other recipient value.
        return (await self.db.execute(update(Notification).where(Notification.user_id == user_id)
                               .values(recipient=placeholder))).rowcount or 0
