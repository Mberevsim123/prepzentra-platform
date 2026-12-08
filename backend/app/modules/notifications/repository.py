"""Notification data access."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.repository import Repository
from app.modules.notifications.models import Notification


class NotificationRepository(Repository[Notification]):
    model = Notification

    def ensure(self, values: dict[str, Any]) -> None:
        """Insert once per dedupe_key; concurrent consumers converge on the same row."""
        # Core INSERT binds through the column's EncryptedString TypeDecorator, so `recipient` is encrypted here too.
        self.db.execute(insert(Notification).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"]))

    def by_dedupe_key_for_update(self, dedupe_key: str) -> Notification | None:
        return self.db.scalar(select(Notification).where(Notification.dedupe_key == dedupe_key).with_for_update()
                              .execution_options(populate_existing=True))

    def by_provider_message_for_update(self, provider_message_id: str) -> Notification | None:
        return self.db.scalar(select(Notification).where(Notification.provider_message_id == provider_message_id)
                              .with_for_update())

    def for_user(self, user_id: uuid.UUID) -> list[Notification]:
        return self.all(select(Notification).where(Notification.user_id == user_id))
