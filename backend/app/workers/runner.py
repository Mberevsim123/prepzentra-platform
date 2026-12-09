"""Broker-less fallback worker: `python -m app.workers.runner` runs the schedule in a single process.
Useful for small deployments and local development without Celery.

All jobs run on one long-lived event loop (so the connection pool is reused); a failing job is logged and retried
on its next tick without stopping the others."""

from __future__ import annotations

import asyncio
import signal
import time

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.workers.tasks import SCHEDULE

log = get_logger(__name__)
_running = True


def _stop(*_):  # type: ignore[no-untyped-def]
    global _running
    _running = False


async def _loop() -> None:
    last = dict.fromkeys(SCHEDULE, 0.0)
    log.info("worker_started", jobs=sorted(SCHEDULE))
    while _running:
        now = time.monotonic()
        for name, (every, fn) in SCHEDULE.items():
            if now - last[name] >= every:
                last[name] = now
                try:
                    await fn()
                except Exception as exc:  # keep the loop alive; failures are logged and retried next tick
                    log.error("scheduled_job_failed", job=name, exc_info=exc)
        await asyncio.sleep(1)
    log.info("worker_stopped")


def main() -> None:
    configure_logging(settings.LOG_LEVEL, settings.LOG_JSON)
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    asyncio.run(_loop())


if __name__ == "__main__":
    main()
