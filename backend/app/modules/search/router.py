from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import rate_limit
from app.modules.search import service
from app.modules.search.schemas import SearchResult

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResult, dependencies=[Depends(rate_limit("search", 120, 60))])
def search(
    q: str = Query(..., min_length=2, max_length=100),
    type: Literal["all", "products", "jobs"] = "all",
    page: int = Query(1, ge=1, le=500),
    page_size: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
) -> SearchResult:
    return service.search(db, q, type, page, page_size)
