from __future__ import annotations

import uuid
from datetime import datetime

from app.core.schemas import ResponseModel


class OutboxOut(ResponseModel):
    id: uuid.UUID
    event_type: str
    status: str
    attempts: int
    last_error: str | None
    created_at: datetime
