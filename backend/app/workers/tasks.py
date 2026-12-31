"""Scheduled and background jobs. Each function is safe to run concurrently on several workers.

Every job is a coroutine. `run_job` is the synchronous bridge used by process entry points that are not
themselves async (Celery tasks, the CLI): it runs one job on a fresh event loop and then disposes of the engine's
connections and the Redis client, because pooled asyncio connections must never be reused from a different event
loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import app.models  # noqa: F401
from app.core.database import SessionLocal, engine
from app.core.logging import get_logger
from app.core.redis import close_redis
from app.events.outbox import dispatch_batch
from app.workers import handlers as _handlers  # noqa: F401

log = get_logger(__name__)

Job = Callable[[], Awaitable[Any]]


async def dispatch_outbox() -> int:
    return await dispatch_batch()


async def reconcile_payments() -> dict[str, Any]:
    from app.modules.payments.service import run_reconciliation

    async with SessionLocal() as db:
        return await run_reconciliation(db)


async def publish_scheduled_content() -> int:
    from app.modules.content.service import run_scheduled_publication

    async with SessionLocal() as db:
        return await run_scheduled_publication(db)


async def expire_jobs() -> int:
    from app.modules.content.service import expire_jobs as _expire

    async with SessionLocal() as db:
        return await _expire(db)


async def expire_orders() -> int:
    from app.modules.commerce.service import expire_orders as _expire

    async with SessionLocal() as db:
        return await _expire(db)


async def notify_subscription_expiry() -> int:
    from app.modules.subscriptions.access import notify_expiry

    async with SessionLocal() as db:
        return await notify_expiry(db)


async def release_expired_grants() -> int:
    from app.modules.fulfilment.service import release_expired_grants as _release

    async with SessionLocal() as db:
        return await _release(db)


async def purge_idempotency() -> int:
    from app.modules.payments.idempotency import purge_expired

    return await purge_expired()


async def purge_expired_tokens() -> int:
    from app.modules.identity.service import purge_expired_tokens as _purge

    async with SessionLocal() as db:
        return await _purge(db)


async def run_agent_tasks() -> int:
    from app.modules.agents.orchestrator import run_due

    return await run_due()


async def maintain_agent_tasks() -> dict[str, int]:
    from app.modules.agents.orchestrator import maintain

    return await maintain()


async def run_agent_schedules() -> int:
    from app.modules.agents.orchestrator import run_schedules

    return await run_schedules()


async def purge_agent_data() -> dict[str, int]:
    from app.modules.agents.orchestrator import purge

    return await purge()


async def run_question_jobs() -> int:
    from app.modules.question_generation.pipeline import run_jobs

    return await run_jobs()


async def monitor_research_sources() -> dict[str, int]:
    from app.modules.agents.research import monitor_sources

    async with SessionLocal() as db:
        return await monitor_sources(db)


async def expire_research_findings() -> int:
    from app.modules.agents.research import expire_findings

    async with SessionLocal() as db:
        return await expire_findings(db)


async def ensure_previews() -> int:
    from app.modules.catalogue.service import ensure_auto_previews

    async with SessionLocal() as db:
        return await ensure_auto_previews(db)


SCHEDULE: dict[str, tuple[float, Job]] = {
    "dispatch-outbox": (1.0, dispatch_outbox),  # an idle tick is one cheap query; keeps deferred scans quick
    "reconcile-payments": (300.0, reconcile_payments),
    "publish-scheduled-content": (60.0, publish_scheduled_content),
    "expire-jobs": (900.0, expire_jobs),
    "auto-previews": (30.0, ensure_previews),  # live materials with a PDF but no preview get one within moments
    "expire-orders": (300.0, expire_orders),
    "subscription-notices": (900.0, notify_subscription_expiry),
    "release-expired-grants": (600.0, release_expired_grants),
    "purge-idempotency": (86400.0, purge_idempotency),
    "purge-expired-tokens": (86400.0, purge_expired_tokens),
    "agents-run": (3.0, run_agent_tasks),          # no-op unless AGENTS_ENABLED and the kill switch is released
    "agents-maintain": (60.0, maintain_agent_tasks),
    "agents-schedules": (60.0, run_agent_schedules),
    "question-jobs": (15.0, run_question_jobs),    # exam questions, made ahead of time; same switches as agents
    "agents-purge": (86400.0, purge_agent_data),
    "research-monitor": (1800.0, monitor_research_sources),   # deterministic source checks (no AI)
    "research-expire": (3600.0, expire_research_findings),
}


def run_job(job: Job) -> Any:
    """Run one async job to completion from synchronous code (Celery task, CLI)."""

    async def _main() -> Any:
        try:
            return await job()
        finally:
            await engine.dispose()
            await close_redis()

    return asyncio.run(_main())
