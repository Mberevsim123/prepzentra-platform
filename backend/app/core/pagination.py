from __future__ import annotations

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequest
from app.core.schemas import PageParams


async def paginate(db: AsyncSession, stmt: Select, params: PageParams, mapper: Any = None) -> dict[str, Any]:
    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = (await db.scalars(stmt.limit(params.page_size).offset(params.offset))).all()
    items = [mapper(r) for r in rows] if mapper else list(rows)
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total}


def apply_sort(stmt: Select, sort: str | None, allowed: dict[str, Any], default: Any) -> Select:
    """Allow-listed sorting: `sort=-created_at` etc. Unknown keys → 400."""
    if not sort:
        return stmt.order_by(default)
    desc = sort.startswith("-")
    key = sort.lstrip("-")
    if key not in allowed:
        raise BadRequest(f"Unsupported sort field '{key}'.", code="INVALID_SORT", details=sorted(allowed))
    col = allowed[key]
    return stmt.order_by(col.desc() if desc else col.asc())
