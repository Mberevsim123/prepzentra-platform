from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.schemas import Page, PageParams
from app.integrations.storage.provider import get_storage
from app.modules.receipts import service
from app.modules.receipts.schemas import ReceiptOut

router = APIRouter(tags=["receipts"])
admin_router = APIRouter(prefix="/admin", tags=["admin: receipts"])


@router.get("/me/receipts", response_model=Page[ReceiptOut])
async def my_receipts(params: PageParams = Depends(), principal: Principal = Depends(require_permission("receipts.read_own")),
                db: AsyncSession = Depends(get_db)):
    return await service.list_my_receipts(db, principal.user.id, params)


@router.get("/receipts/{receipt_id}", response_model=ReceiptOut)
async def get_receipt(receipt_id: uuid.UUID, principal: Principal = Depends(require_permission("receipts.read_own")),
                db: AsyncSession = Depends(get_db)):
    return await service.view_receipt(db, receipt_id, principal.user.id, principal.has("receipts.read_all"))


@router.get("/receipts/{receipt_id}/download")
async def download_receipt(receipt_id: uuid.UUID, principal: Principal = Depends(require_permission("receipts.read_own")),
                     db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    f = await service.download_receipt(db, receipt_id, principal.user.id, principal.has("receipts.read_all"))
    return StreamingResponse(await get_storage().stream(f.object_key), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{f.filename}"',
                                      "X-Content-Checksum-SHA256": f.checksum or "",
                                      "Cache-Control": "private, no-store"})


@admin_router.get("/receipts", response_model=Page[ReceiptOut])
async def admin_receipts(params: PageParams = Depends(), user_id: uuid.UUID | None = None, order_id: uuid.UUID | None = None,
                   generation_status: Literal["PENDING", "GENERATED", "FAILED"] | None = None,
                   receipt_number: str | None = Query(None, max_length=40),
                   principal: Principal = Depends(require_permission("receipts.read_all")), db: AsyncSession = Depends(get_db)):
    return await service.list_receipts(db, params, user_id=user_id, order_id=order_id, generation_status=generation_status,
                                 receipt_number=receipt_number)


@admin_router.post("/receipts/{receipt_id}/regenerate", response_model=ReceiptOut, status_code=202)
async def regenerate_receipt(receipt_id: uuid.UUID, principal: Principal = Depends(require_permission("receipts.manage")),
                       db: AsyncSession = Depends(get_db)):
    return await service.regenerate_receipt(db, principal.user.id, receipt_id)
