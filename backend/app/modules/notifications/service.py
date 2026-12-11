"""Notification delivery with logical de-duplication (plan §16.5)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.time import utcnow
from app.integrations.email.provider import EmailError, EmailMessage, get_email_provider
from app.integrations.sms.provider import SmsError, SmsMessage, get_sms_provider, normalise_phone, sms_enabled
from app.modules.audit import service as audit
from app.modules.notifications.models import Notification, NotificationStatus
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.templates import render, render_sms

log = get_logger(__name__)

_PROBLEM = {NotificationStatus.BOUNCED, NotificationStatus.COMPLAINED, NotificationStatus.FAILED}

_DONE = {NotificationStatus.SENT, NotificationStatus.DELIVERED, NotificationStatus.BOUNCED,
         NotificationStatus.COMPLAINED, NotificationStatus.FAILED}


async def send_email(
    db: AsyncSession,
    *,
    template: str,
    recipient: str,
    dedupe_key: str,
    context: dict[str, Any],
    user_id: uuid.UUID | None = None,
    category: str = "transactional",
) -> Notification:
    """Send once per `dedupe_key`. Temporary failures raise (outbox retries); permanent failures are recorded."""
    repo = NotificationRepository(db)
    await repo.ensure(dict(id=uuid.uuid4(), user_id=user_id, channel="email", template=template, category=category,
                     recipient=recipient, dedupe_key=dedupe_key, status=NotificationStatus.PENDING, attempts=0,
                     created_at=utcnow()))
    n = await repo.by_dedupe_key_for_update(dedupe_key)
    if n.status in _DONE:
        return n
    subject, text, html = render(template, context)
    n.attempts += 1
    try:
        msg_id = await get_email_provider().send(
            EmailMessage(to=recipient, subject=subject, text=text, html=html, idempotency_key=dedupe_key,
                         tags={"template": template})
        )
    except EmailError as exc:
        n.last_error = str(exc)[:500]
        if exc.permanent:
            n.status = NotificationStatus.FAILED
            log.error("email_permanent_failure", template=template, notification_id=str(n.id))
            return n
        await db.commit()  # persist attempt count before the outbox retries
        raise
    n.status = NotificationStatus.SENT
    n.provider_message_id = msg_id
    n.sent_at = utcnow()
    n.last_error = None
    return n


async def send_sms(
    db: AsyncSession,
    *,
    template: str,
    phone: str | None,
    dedupe_key: str,
    context: dict[str, Any],
    user_id: uuid.UUID | None = None,
    category: str = "transactional",
) -> Notification | None:
    """Text the user once per `dedupe_key`, if SMS is enabled and they have a usable mobile number.

    Same guarantees as e-mail: temporary failures raise (the outbox retries; the e-mail already sent is de-duplicated),
    permanent failures are recorded in the delivery log.
    """
    to = normalise_phone(phone)
    if not sms_enabled() or to is None:
        return None
    repo = NotificationRepository(db)
    await repo.ensure(dict(id=uuid.uuid4(), user_id=user_id, channel="sms", template=template, category=category,
                     recipient=to, dedupe_key=dedupe_key, status=NotificationStatus.PENDING, attempts=0,
                     created_at=utcnow()))
    n = await repo.by_dedupe_key_for_update(dedupe_key)
    if n.status in _DONE:
        return n
    text = render_sms(template, context)
    n.attempts += 1
    try:
        msg_id = await get_sms_provider().send(SmsMessage(to=to, text=text, idempotency_key=dedupe_key))
    except SmsError as exc:
        n.last_error = str(exc)[:500]
        if exc.permanent:
            n.status = NotificationStatus.FAILED
            log.error("sms_permanent_failure", template=template, notification_id=str(n.id))
            return n
        await db.commit()
        raise
    n.status = NotificationStatus.SENT
    n.provider_message_id = msg_id
    n.sent_at = utcnow()
    n.last_error = None
    return n


async def apply_delivery_event(db: AsyncSession, *, provider_message_id: str, event: str) -> bool:
    n = await NotificationRepository(db).by_provider_message_for_update(provider_message_id)
    if n is None:
        return False
    mapping = {
        "delivered": NotificationStatus.DELIVERED,
        "bounced": NotificationStatus.BOUNCED,
        "complained": NotificationStatus.COMPLAINED,
        "failed": NotificationStatus.FAILED,
    }
    new = mapping.get(event)
    if new is None:
        return False
    if n.status in _PROBLEM and new == NotificationStatus.DELIVERED:
        return True  # provider events can arrive out of order; never mask a bounce/complaint with "delivered"
    n.status = new
    if new == NotificationStatus.DELIVERED:
        n.delivered_at = utcnow()
    if new in (NotificationStatus.BOUNCED, NotificationStatus.FAILED, NotificationStatus.COMPLAINED):
        log.warning("email_delivery_problem", status=new, notification_id=str(n.id))
    return True


async def handle_delivery_webhook(db: AsyncSession, *, provider_message_id: str, event: str) -> bool:
    ok = await apply_delivery_event(db, provider_message_id=provider_message_id, event=event)
    if ok and event != "delivered":
        audit.record(db, action="notifications.delivery_problem", outcome=event.upper(),
                     details={"provider_message_id": provider_message_id})
    await db.commit()
    return ok


# ------------------------------------------------------------------------------------------ administration
async def list_notifications(db: AsyncSession, params: Any, **filters: Any) -> dict[str, Any]:
    repo = NotificationRepository(db)
    return await repo.page(repo.stmt(**filters), params)


async def failed_delivery_count(db: AsyncSession) -> int:
    return await NotificationRepository(db).failed_count()


async def erase_user(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Data-subject erasure: drop the e-mail addresses and phone numbers from the delivery log (caller commits)."""
    return await NotificationRepository(db).erase_recipient(user_id, "erased")
