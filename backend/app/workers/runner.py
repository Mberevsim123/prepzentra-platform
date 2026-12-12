"""Single-process job runner: every scheduled job (outbox dispatch, payment reconciliation, expiries, purges) on its own
interval inside one long-lived event loop.

It is the lightweight alternative to Celery worker + beat for development and small deployments: the app is imported
once, the database pool and Redis client are reused, and an idle tick costs one cheap query. Durable state lives in
PostgreSQL (outbox rows, payments), so stopping the runner at any point loses nothing; work resumes on the next tick.
"""

from __future__ import annotations

import asyncio
import signal
import time
from collections.abc import Mapping

from app.core.config import settings
from app.core.database import engine
from app.core.logging import configure_logging, get_logger
from app.core.redis import close_redis
from app.workers.tasks import SCHEDULE, Job

log = get_logger(__name__)


async def _loop(name: str, every: float, job: Job, stop: asyncio.Event) -> None:
    while not stop.is_set():
        started = time.perf_counter()
        try:
            result = await job()
            if result:
                log.info("job_ran", job=name, result=result if isinstance(result, (int, str)) else str(result)[:200],
                         duration_ms=round((time.perf_counter() - started) * 1000, 1))
        except Exception:  # noqa: BLE001 - one failing job must not stop the others; it retries next tick
            log.error("job_failed", exc_info=True, job=name)
        try:
            await asyncio.wait_for(stop.wait(), timeout=every)
        except TimeoutError:
            pass


async def run(schedule: Mapping[str, tuple[float, Job]] | None = None, stop: asyncio.Event | None = None) -> None:
    from app.workers import handlers as _handlers  # noqa: F401  (register outbox consumers)

    if schedule is None:  # real run (the tests pass their own schedule and keep pytest's logging)
        configure_logging(settings.LOG_LEVEL, settings.LOG_JSON)
    schedule = schedule or SCHEDULE
    stop = stop or asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # not the main thread (tests) or unsupported platform
            pass
    from app.workers.isolation import prewarm

    loop.run_in_executor(None, prewarm)  # PDF fork server ready before the first deferred scan
    log.info("runner_started", jobs={name: every for name, (every, _) in schedule.items()})
    try:
        await asyncio.gather(*(_loop(name, every, job, stop) for name, (every, job) in schedule.items()))
    finally:
        await engine.dispose()
        await close_redis()
        log.info("runner_stopped")
