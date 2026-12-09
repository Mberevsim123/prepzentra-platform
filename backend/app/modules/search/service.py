"""Unified full-text search (plan §6.10, §9.2). A read model over catalogue and content: each owning module
supplies its own searchable selectable, so this module never depends on their tables."""

from __future__ import annotations

from sqlalchemy import func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.text import safe_snippet
from app.modules.catalogue import service as catalogue
from app.modules.content import service as content
from app.modules.search.schemas import SearchHit, SearchResult


async def search(db: AsyncSession, q: str, kind: str, page: int, page_size: int) -> SearchResult:
    tsq = func.websearch_to_tsquery("english", q)
    parts = []
    if kind in ("all", "products"):
        parts.append(catalogue.product_search_selectable(tsq))
    if kind in ("all", "jobs"):
        parts.append(content.job_search_selectable(tsq))
    u = union_all(*parts).subquery() if len(parts) > 1 else parts[0].subquery()
    total = await db.scalar(select(func.count()).select_from(u)) or 0
    rows = (await db.execute(select(u).order_by(u.c.rank.desc(), u.c.id).limit(page_size).offset((page - 1) * page_size))).all()
    items = [SearchHit(type=r.type, id=str(r.id), slug=r.slug, title=r.title, summary=r.summary, rank=float(r.rank),
                       snippet=safe_snippet(r.snippet), price_kobo=r.price_kobo) for r in rows]
    return SearchResult(query=q, items=items, page=page, page_size=page_size, total=total)
