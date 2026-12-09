from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.fulfilment.service import prepare_entitlement_file


@handles("entitlement.created")
async def on_entitlement_created(db: AsyncSession, p: dict[str, Any], ev: OutboxEvent) -> None:
    await prepare_entitlement_file(db, uuid.UUID(p["entitlement_id"]))
