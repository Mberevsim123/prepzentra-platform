"""Scheduled and background jobs. Each function is safe to run concurrently on several workers."""

from __future__ import annotations

from typing import Any

import app.models  # noqa: F401
from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.events.outbox import dispatch_batch
from app.workers import handlers as _handlers  # noqa: F401

log = get_logger(__name__)


def dispatch_outbox() -> int:
    return dispatch_batch()


def reconcile_payments() -> dict[str, Any]:
    from app.modules.payments.service import run_reconciliation

    with SessionLocal() as db:
        return run_reconciliation(db)


def publish_scheduled_content() -> int:
    from app.modules.content.service import run_scheduled_publication

    with SessionLocal() as db:
        return run_scheduled_publication(db)


def expire_jobs() -> int:
    from app.modules.content.service import expire_jobs as _expire

    with SessionLocal() as db:
        return _expire(db)


def expire_orders() -> int:
    from app.modules.commerce.service import expire_orders as _expire

    with SessionLocal() as db:
        return _expire(db)


def release_expired_grants() -> int:
    from app.modules.fulfilment.service import release_expired_grants as _release

    with SessionLocal() as db:
        return _release(db)


def purge_idempotency() -> int:
    from app.modules.payments.idempotency import purge_expired

    return purge_expired()


def purge_expired_tokens() -> int:
    from app.modules.identity.service import purge_expired_tokens as _purge

    with SessionLocal() as db:
        return _purge(db)


SCHEDULE: dict[str, tuple[float, Any]] = {
    "dispatch-outbox": (5.0, dispatch_outbox),
    "reconcile-payments": (300.0, reconcile_payments),
    "publish-scheduled-content": (60.0, publish_scheduled_content),
    "expire-jobs": (900.0, expire_jobs),
    "expire-orders": (300.0, expire_orders),
    "release-expired-grants": (600.0, release_expired_grants),
    "purge-idempotency": (86400.0, purge_idempotency),
    "purge-expired-tokens": (86400.0, purge_expired_tokens),
}
