"""Database access for the test suite.

The application is fully async. Test functions stay synchronous (FastAPI's TestClient drives the async app on
its own event loop), so tests use:

* `SessionLocal` — a *synchronous* session on a test-only engine, for arranging rows and asserting on state;
* `run_db(fn)` — run an async service call (`fn(db: AsyncSession)`) to completion on a fresh event loop.
  The app engine uses NullPool in tests (`DB_NULL_POOL=true`), so no pooled connection crosses event loops.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

T = TypeVar("T")

sync_engine = create_engine(settings.DATABASE_URL, pool_size=5, max_overflow=20, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=sync_engine, autoflush=True, expire_on_commit=False)


def run(coro: Awaitable[T]) -> T:
    """Run a coroutine from synchronous test code."""

    async def _main() -> T:
        return await coro

    return asyncio.run(_main())


def emit_event(event_type: str, payload: dict[str, Any], *, commit: bool = True, **kw: Any) -> None:
    """Write an outbox event through the real (async) `emit`, then commit or roll back."""
    from app.events.outbox import emit

    async def _do(db: AsyncSession) -> None:
        await emit(db, event_type, payload, **kw)
        await (db.commit() if commit else db.rollback())

    run_db(_do)


def run_db(fn: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Run `fn` with a fresh application (async) session and return its result."""
    from app.core.database import SessionLocal as AsyncSessionLocal

    async def _main() -> Any:
        async with AsyncSessionLocal() as db:
            return await fn(db)

    return asyncio.run(_main())
