from __future__ import annotations

import uuid
from datetime import datetime

from app.core.schemas import ResponseModel


class NotificationOut(ResponseModel):
    """Delivery log entry. `recipient` is decrypted for authorised support staff only."""

    id: uuid.UUID
    user_id: uuid.UUID | None
    channel: str
    template: str
    category: str
    recipient: str
    status: str
    attempts: int
    last_error: str | None
    provider_message_id: str | None
    created_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None
