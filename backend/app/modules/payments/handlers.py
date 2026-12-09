from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.payments.service import process_webhook_event


@handles("webhook.paystack")
async def on_paystack_webhook(db: AsyncSession, p: dict[str, Any], ev: OutboxEvent) -> None:
    await process_webhook_event(db, uuid.UUID(p["webhook_event_id"]))
