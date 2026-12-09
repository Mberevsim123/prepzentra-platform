"""Mandatory financial idempotency (plan §10).

Processing order: actor already authenticated/authorised by dependencies → key validated → canonical request
hash → claim via UNIQUE(actor_id, operation, key) → execute → persist result → replay on retry.
Claims and results are written in their own short transactions so the business operation's transactions
(and any rollback) never interfere with the idempotency record.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from fastapi import Header
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.exceptions import AppError, BadRequest, Conflict, error_body
from app.core.logging import get_logger
from app.core.time import utcnow
from app.modules.payments.models import FinancialIdempotency

log = get_logger(__name__)

IN_PROGRESS, COMPLETED, ERROR = "IN_PROGRESS", "COMPLETED", "ERROR"
# A claim still IN_PROGRESS after this long belongs to a crashed worker (provider calls time out in seconds).
# The underlying operations are themselves guarded (one active payment per order, row locks, refund ceilings),
# so a takeover can never double-charge; without it the key would be blocked forever.
STALE_CLAIM_AFTER = timedelta(minutes=10)
_NON_FINAL_CODES = {"IDEMPOTENCY_IN_PROGRESS", "RATE_LIMITED", "SERVICE_UNAVAILABLE", "PAYMENT_IN_PROGRESS"}


def idempotency_key(idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> str:
    if not idempotency_key:
        raise BadRequest("An Idempotency-Key header (UUID v4) is required for this operation.",
                         code="IDEMPOTENCY_KEY_REQUIRED")
    try:
        parsed = uuid.UUID(idempotency_key)
    except ValueError:
        parsed = None
    if parsed is None or parsed.version != 4 or str(parsed) != idempotency_key.lower():
        raise BadRequest("Idempotency-Key must be a canonical UUID v4.", code="IDEMPOTENCY_KEY_REQUIRED")
    return idempotency_key.lower()


def canonical_hash(operation: str, params: dict[str, Any], body: Any) -> str:
    canonical = json.dumps({"operation": operation, "params": params, "body": body}, sort_keys=True,
                           separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _replay(rec: FinancialIdempotency) -> JSONResponse:
    return JSONResponse(rec.response_body, status_code=rec.response_code or 200, headers={"Idempotent-Replayed": "true"})


async def _claim(actor_id: uuid.UUID, operation: str, key: str, request_hash: str) -> tuple[bool, FinancialIdempotency | None]:
    now = utcnow()
    async with SessionLocal() as db:
        inserted = (await db.execute(
            insert(FinancialIdempotency)
            .values(id=uuid.uuid4(), actor_id=actor_id, operation=operation, key=key, request_hash=request_hash,
                    state=IN_PROGRESS, created_at=now, updated_at=now,
                    expires_at=now + timedelta(days=settings.IDEMPOTENCY_RETENTION_DAYS))
            .on_conflict_do_nothing(index_elements=["actor_id", "operation", "key"])
            .returning(FinancialIdempotency.id)
        )).scalar_one_or_none()
        await db.commit()
        if inserted is not None:
            return True, None
        rec = await db.scalar(select(FinancialIdempotency).where(FinancialIdempotency.actor_id == actor_id,
                                                           FinancialIdempotency.operation == operation,
                                                           FinancialIdempotency.key == key))
        stale = rec is not None and rec.state == IN_PROGRESS and rec.updated_at < now - STALE_CLAIM_AFTER
        if rec is not None and (rec.state == ERROR or stale) and rec.request_hash == request_hash:
            # A previous attempt failed or its worker died: atomically re-claim it (compare-and-set on state and
            # updated_at so only one concurrent retry wins).
            reclaimed = (await db.execute(
                update(FinancialIdempotency)
                .where(FinancialIdempotency.id == rec.id, FinancialIdempotency.state == rec.state,
                       FinancialIdempotency.updated_at == rec.updated_at)
                .values(state=IN_PROGRESS, updated_at=now)
                .returning(FinancialIdempotency.id)
            )).scalar_one_or_none()
            await db.commit()
            if reclaimed is not None:
                if stale:
                    log.warning("idempotency_stale_claim_taken_over", operation=operation, record_id=str(rec.id))
                return True, None
            rec = await db.get(FinancialIdempotency, rec.id)
        return False, rec


async def _finish(actor_id: uuid.UUID, operation: str, key: str, *, state: str, code: int | None = None,
            body: Any = None, resource_id: str | None = None) -> None:
    async with SessionLocal() as db:
        await db.execute(
            update(FinancialIdempotency)
            .where(FinancialIdempotency.actor_id == actor_id, FinancialIdempotency.operation == operation,
                   FinancialIdempotency.key == key)
            .values(state=state, response_code=code, response_body=body, resource_id=resource_id, updated_at=utcnow())
        )
        await db.commit()


async def run_idempotent(
    *,
    actor_id: uuid.UUID,
    operation: str,
    key: str,
    params: dict[str, Any],
    body: Any,
    fn: Callable[[], Awaitable[tuple[int, dict[str, Any]]]],
) -> JSONResponse:
    request_hash = canonical_hash(operation, params, body)
    owned, rec = await _claim(actor_id, operation, key, request_hash)
    if not owned:
        assert rec is not None
        if rec.request_hash != request_hash:
            raise Conflict("Idempotency-Key was already used with a different request.", code="IDEMPOTENCY_KEY_REUSED")
        if rec.state == COMPLETED:
            return _replay(rec)
        raise Conflict("An identical request is still being processed.", code="IDEMPOTENCY_IN_PROGRESS",
                       headers={"Retry-After": "2"})
    try:
        status_code, payload = await fn()
    except AppError as exc:
        if exc.code in _NON_FINAL_CODES or exc.status_code >= 500:
            await _finish(actor_id, operation, key, state=ERROR)
            raise
        body_out = error_body(exc.code, exc.message, exc.details)
        await _finish(actor_id, operation, key, state=COMPLETED, code=exc.status_code, body=body_out)
        return JSONResponse(body_out, status_code=exc.status_code, headers=exc.headers)
    except Exception:
        await _finish(actor_id, operation, key, state=ERROR)
        raise
    resource_id = str(payload.get("id")) if isinstance(payload, dict) and payload.get("id") else None
    await _finish(actor_id, operation, key, state=COMPLETED, code=status_code, body=payload, resource_id=resource_id)
    return JSONResponse(payload, status_code=status_code)


async def purge_expired() -> int:
    """Remove completed records past retention. Unresolved (IN_PROGRESS/ERROR) records never expire."""
    async with SessionLocal() as db:
        res = await db.execute(FinancialIdempotency.__table__.delete().where(
            FinancialIdempotency.state == COMPLETED, FinancialIdempotency.expires_at < utcnow()))
        await db.commit()
        return res.rowcount or 0
