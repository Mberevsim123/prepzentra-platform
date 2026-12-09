from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.modules.ai import service

admin_router = APIRouter(prefix="/admin/ai", tags=["admin: ai"])


@admin_router.post("/products/{product_id}/classify")
async def classify_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("ai.use")),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Suggest tags/summary for staff review. Suggestions are never applied automatically."""
    return await service.classify_product(db, principal.user.id, product_id)
