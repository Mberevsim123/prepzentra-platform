from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.fulfilment.service import prepare_entitlement_file


@handles("entitlement.created")
def on_entitlement_created(db: Session, p: dict[str, Any], ev: OutboxEvent) -> None:
    prepare_entitlement_file(db, uuid.UUID(p["entitlement_id"]))
