"""Celery worker + beat configuration. Celery only transports *triggers*; durable state lives in PostgreSQL
(outbox, payments, receipts), so a lost broker message is harmless — the next tick picks the work up.

Celery's prefork workers are synchronous, so each task runs its async job on a fresh event loop via `run_job`."""

from __future__ import annotations

from celery import Celery

from app.core.config import settings
from app.core.logging import configure_logging
from app.workers import tasks

configure_logging(settings.LOG_LEVEL, settings.LOG_JSON)

celery = Celery("prepzendra", broker=settings.CELERY_BROKER_URL or settings.REDIS_URL)
celery.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=600,
    task_soft_time_limit=540,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    beat_schedule={name: {"task": f"prepzendra.{name}", "schedule": every}
                   for name, (every, _) in tasks.SCHEDULE.items()},
)


def _register(name: str, fn):  # type: ignore[no-untyped-def]
    @celery.task(name=f"prepzendra.{name}")
    def _task():  # type: ignore[no-untyped-def]
        return tasks.run_job(fn)

    return _task


for _name, (_every, _fn) in tasks.SCHEDULE.items():
    _register(_name, _fn)
