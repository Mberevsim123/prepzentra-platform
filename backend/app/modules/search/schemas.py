from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class SearchHit(BaseModel):
    type: Literal["product", "job"]
    id: str
    slug: str
    title: str
    summary: str | None
    rank: float
    snippet: str | None = None
    price_kobo: int | None = None


class SearchResult(BaseModel):
    query: str
    items: list[SearchHit]
    page: int
    page_size: int
    total: int
