"""Transactional outbox (plan §16.1, §16.3).

`emit()` writes the event in the caller's transaction. `dispatch_batch()` claims due events with
`FOR UPDATE SKIP LOCKED`, runs every registered (idempotent) handler, and marks the event DONE, or
reschedules with exponential back-off, or marks it FAILED after `OUTBOX_MAX_ATTEMPTS`.
Delivery is at-least-once; handlers must tolerate duplicates.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.core.request_context import get_correlation_id, reset_correlation_id, set_correlation_id
from app.core.time import utcnow
from app.events.models import OutboxEvent, OutboxStatus

log = get_logger(__name__)

Handler = Callable[[AsyncSession, dict[str, Any], OutboxEvent], Awaitable[None]]
_registry: dict[str, list[Handler]] = defaultdict(list)

LOCK_SECONDS = 300


def handles(*event_types: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        for et in event_types:
            if fn not in _registry[et]:
                _registry[et].append(fn)
        return fn

    return deco


def registered_handlers() -> dict[str, list[Handler]]:
    return _registry


async def emit(
    db: AsyncSession,
    event_type: str,
    payload: dict[str, Any],
    *,
    dedupe_key: str | None = None,
    version: int = 1,
    delay_seconds: int = 0,
) -> None:
    """Persist an event inside the current transaction. `dedupe_key` suppresses logical duplicates."""
    stmt = insert(OutboxEvent).values(
        id=uuid.uuid4(),
        event_type=event_type,
        event_version=version,
        payload=_jsonable(payload),
        dedupe_key=dedupe_key,
        status=OutboxStatus.PENDING,
        attempts=0,
        next_attempt_at=utcnow() + timedelta(seconds=delay_seconds),
        correlation_id=get_correlation_id(),
        created_at=utcnow(),
    )
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(index_elements=["dedupe_key"])
    await db.execute(stmt)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def _claim(limit: int) -> list[uuid.UUID]:
    now = utcnow()
    async with SessionLocal() as db:
        ids = (await db.scalars(
            select(OutboxEvent.id)
            .where(
                or_(
                    (OutboxEvent.status == OutboxStatus.PENDING) & (OutboxEvent.next_attempt_at <= now),
                    (OutboxEvent.status == OutboxStatus.PROCESSING) & (OutboxEvent.locked_until < now),
                )
            )
            .order_by(OutboxEvent.next_attempt_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )).all()
        if ids:
            await db.execute(
                update(OutboxEvent)
                .where(OutboxEvent.id.in_(ids))
                .values(status=OutboxStatus.PROCESSING, locked_until=now + timedelta(seconds=LOCK_SECONDS))
            )
        await db.commit()
        return list(ids)


def _backoff_seconds(attempts: int) -> int:
    return min(2 ** attempts * 5, 3600)


async def process_event(event_id: uuid.UUID) -> bool:
    async with SessionLocal() as db:
        ev = await db.get(OutboxEvent, event_id)
        if ev is None or ev.status == OutboxStatus.DONE:
            return True
        token = set_correlation_id(ev.correlation_id)
        event_type = ev.event_type  # read now: rollback() expires loaded objects
        handlers = _registry.get(ev.event_type, [])
        try:
            payload = dict(ev.payload)
            for handler in handlers:
                await handler(db, payload, ev)
            ev = await db.get(OutboxEvent, event_id)
            ev.status = OutboxStatus.DONE
            ev.processed_at = utcnow()
            ev.attempts += 1
            ev.locked_until = None
            ev.last_error = None
            await db.commit()
            return True
        except Exception as exc:
            await db.rollback()
            log.error("outbox_handler_failed", event_type=event_type, event_id=str(event_id), exc_info=exc)
            async with SessionLocal() as db2:
                ev2 = await db2.get(OutboxEvent, event_id)
                ev2.attempts += 1
                ev2.last_error = f"{type(exc).__name__}: {str(exc)[:500]}"
                ev2.locked_until = None
                if ev2.attempts >= settings.OUTBOX_MAX_ATTEMPTS:
                    ev2.status = OutboxStatus.FAILED
                    log.error("outbox_event_failed_permanently", event_type=ev2.event_type, event_id=str(event_id))
                else:
                    ev2.status = OutboxStatus.PENDING
                    ev2.next_attempt_at = utcnow() + timedelta(seconds=_backoff_seconds(ev2.attempts))
                await db2.commit()
            return False
        finally:
            reset_correlation_id(token)


async def dispatch_batch(limit: int | None = None) -> int:
    ids = await _claim(limit or settings.OUTBOX_BATCH_SIZE)
    for event_id in ids:
        await process_event(event_id)
    return len(ids)


async def drain(max_rounds: int = 25) -> int:
    """Process until no due events remain (used by tests and the CLI)."""
    total = 0
    for _ in range(max_rounds):
        n = await dispatch_batch()
        total += n
        if n == 0:
            break
    return total


async def retry_failed(db: AsyncSession, event_id: uuid.UUID) -> bool:
    ev = await db.get(OutboxEvent, event_id)
    if ev is None or ev.status != OutboxStatus.FAILED:
        return False
    ev.status = OutboxStatus.PENDING
    ev.attempts = 0
    ev.next_attempt_at = utcnow()
    return True


# ------------------------------------------------------------------------------------------ operations console
async def list_events(db: AsyncSession, params: Any, status: str | None) -> dict[str, Any]:
    from app.core.pagination import paginate

    stmt = select(OutboxEvent)
    if status:
        stmt = stmt.where(OutboxEvent.status == status)
    return await paginate(db, stmt.order_by(OutboxEvent.created_at.desc()), params)


async def status_counts(db: AsyncSession) -> dict[str, int]:
    counts = dict((await db.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status))).all())
    return {s: int(counts.get(s, 0)) for s in (OutboxStatus.PENDING, OutboxStatus.PROCESSING, OutboxStatus.DONE,
                                               OutboxStatus.FAILED)}
