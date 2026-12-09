"""Repository base: the only layer that builds queries against the ORM.

Repositories add/read/lock rows and flush; they never commit (the service owns the unit of work) and never raise
domain errors (the service decides what "not found" means). Batch loaders (`get_many`) exist so services can
serialise lists without N+1 queries. Every method that reaches the database is a coroutine; `add` only stages an
object in the session and stays synchronous.
"""

from __future__ import annotations

import inspect
import uuid
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import paginate
from app.core.schemas import PageParams

M = TypeVar("M")

PageMapper = Callable[[list[Any]], list[Any] | Awaitable[list[Any]]]


class Repository(Generic[M]):
    model: type[M]

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ---- single rows
    async def get(self, id_: Any) -> M | None:
        return await self.db.get(self.model, id_)

    async def get_for_update(self, id_: Any) -> M | None:
        # populate_existing: a locked read must see the committed row, not a stale identity-map copy.
        stmt = select(self.model).where(self.model.id == id_).with_for_update()  # type: ignore[attr-defined]
        return await self.db.scalar(stmt.execution_options(populate_existing=True))

    async def exists(self, **filters: Any) -> bool:
        stmt = select(self.model.id).filter_by(**filters).limit(1)  # type: ignore[attr-defined]
        return await self.db.scalar(stmt) is not None

    def add(self, obj: M) -> M:
        self.db.add(obj)
        return obj

    async def add_and_flush(self, obj: M) -> M:
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def delete(self, obj: M) -> None:
        await self.db.delete(obj)

    # ---- batches (N+1 avoidance)
    async def get_many(self, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, M]:
        wanted = {i for i in ids if i is not None}
        if not wanted:
            return {}
        rows = (await self.db.scalars(select(self.model).where(self.model.id.in_(wanted)))).all()  # type: ignore[attr-defined]
        return {r.id: r for r in rows}  # type: ignore[attr-defined]

    # ---- lists
    async def all(self, stmt: Select) -> list[M]:
        return list((await self.db.scalars(stmt)).all())

    async def page(self, stmt: Select, params: PageParams, mapper: PageMapper | None = None) -> dict[str, Any]:
        """Paginate; `mapper` (sync or async) receives the whole page so it can batch-load related rows."""
        result = await paginate(self.db, stmt, params)
        if mapper is not None:
            mapped = mapper(result["items"])
            result["items"] = await mapped if inspect.isawaitable(mapped) else mapped
        return result
