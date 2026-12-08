from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.core.schemas import ResponseModel


class AuditOut(ResponseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    resource_type: str | None
    resource_id: str | None
    outcome: str
    correlation_id: str | None
    details: dict[str, Any] | None
    timestamp: datetime
