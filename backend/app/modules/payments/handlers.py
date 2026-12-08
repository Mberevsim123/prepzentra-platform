from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.payments.service import process_webhook_event


@handles("webhook.paystack")
def on_paystack_webhook(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    process_webhook_event(db, uuid.UUID(p["webhook_event_id"]))
