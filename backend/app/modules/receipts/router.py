from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.schemas import Page, PageParams
from app.integrations.storage.provider import get_storage
from app.modules.receipts import service
from app.modules.receipts.schemas import ReceiptOut

router = APIRouter(tags=["receipts"])


@router.get("/me/receipts", response_model=Page[ReceiptOut])
def my_receipts(params: PageParams = Depends(), principal: Principal = Depends(require_permission("receipts.read_own")),
                db: Session = Depends(get_db)):
    return service.list_my_receipts(db, principal.user.id, params)


@router.get("/receipts/{receipt_id}", response_model=ReceiptOut)
def get_receipt(receipt_id: uuid.UUID, principal: Principal = Depends(require_permission("receipts.read_own")),
                db: Session = Depends(get_db)):
    return service.view_receipt(db, receipt_id, principal.user.id, principal.has("receipts.read_all"))


@router.get("/receipts/{receipt_id}/download")
def download_receipt(receipt_id: uuid.UUID, principal: Principal = Depends(require_permission("receipts.read_own")),
                     db: Session = Depends(get_db)) -> StreamingResponse:
    f = service.download_receipt(db, receipt_id, principal.user.id, principal.has("receipts.read_all"))
    return StreamingResponse(get_storage().stream(f.object_key), media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="{f.filename}"',
                                      "X-Content-Checksum-SHA256": f.checksum or "",
                                      "Cache-Control": "private, no-store"})
