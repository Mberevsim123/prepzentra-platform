"""Email provider delivery webhooks (plan §16.5). Authenticated by HMAC-SHA256 over the raw body."""

from __future__ import annotations

import hashlib
import hmac
import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Forbidden, ValidationFailed
from app.modules.notifications.service import handle_delivery_webhook

router = APIRouter(tags=["webhooks"])

_EVENT_MAP = {"email.delivered": "delivered", "delivered": "delivered", "email.bounced": "bounced", "bounce": "bounced",
              "bounced": "bounced", "email.complained": "complained", "complaint": "complained",
              "spam_complaint": "complained", "email.failed": "failed", "failed": "failed"}


def sign_email_webhook(body: bytes) -> str:
    return hmac.new(settings.EMAIL_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()


@router.post("/webhooks/email")
async def email_webhook(request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
    raw = await request.body()
    supplied = request.headers.get("x-email-signature", "")
    if not supplied or not hmac.compare_digest(sign_email_webhook(raw), supplied.lower()):
        raise Forbidden("Invalid webhook signature.", code="INVALID_SIGNATURE")
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("not an object")
        event = _EVENT_MAP.get(str(payload.get("type", "")).lower())
        data = payload.get("data") or {}
        message_id = str(data.get("email_id") or data.get("message_id") or payload.get("MessageID") or "")
    except (ValueError, AttributeError):
        raise ValidationFailed("Malformed webhook payload.", code="MALFORMED_WEBHOOK")
    if not event or not message_id:
        return {"status": "ignored"}
    from starlette.concurrency import run_in_threadpool

    def apply() -> bool:
        return handle_delivery_webhook(db, provider_message_id=message_id[:128], event=event)

    found = await run_in_threadpool(apply)
    return {"status": "applied" if found else "unknown_message"}
