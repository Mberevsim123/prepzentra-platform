from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.rate_limit import client_ip, hit
from app.core.schemas import Page, PageParams
from app.integrations.storage.provider import get_storage
from app.modules.fulfilment import service
from app.modules.fulfilment.schemas import (
    DownloadEventOut,
    EntitlementAdminOut,
    EntitlementOut,
    EntitlementStatusIn,
    ExtraDownloadsIn,
    GrantOut,
    RedeemIn,
)
from app.modules.payments.guards import customer_financial

router = APIRouter(tags=["fulfilment"])
admin_router = APIRouter(prefix="/admin", tags=["admin: fulfilment"])


@router.get("/me/entitlements", response_model=Page[EntitlementOut])
async def my_entitlements(params: PageParams = Depends(), principal: Principal = Depends(require_permission("downloads.redeem")),
                    db: AsyncSession = Depends(get_db)):
    return await service.list_my_entitlements(db, principal.user.id, params)


@router.post("/entitlements/{entitlement_id}/grants", status_code=201, response_model=GrantOut)
async def create_grant(entitlement_id: uuid.UUID, request: Request,
                 principal: Principal = Depends(customer_financial("downloads.redeem", "download_grant", 20, 3600)),
                 db: AsyncSession = Depends(get_db)) -> GrantOut:
    issued = await service.issue_grant(db, principal.user.id, entitlement_id, client_ip(request),
                                 request.headers.get("user-agent"))
    return GrantOut(token=issued.token, expires_at=issued.grant.expires_at.isoformat(),
                    redeem_url=f"{settings.API_PREFIX}/downloads/redeem")


@router.post("/downloads/redeem")
async def redeem(body: RedeemIn, request: Request, principal: Principal = Depends(require_permission("downloads.redeem")),
           db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    await hit("download_redeem", f"user:{principal.user.id}", 30, 3600)
    r = await service.redeem(db, principal.user.id, body.token, client_ip(request), request.headers.get("user-agent"))
    headers = {"Content-Disposition": f'attachment; filename="{r.filename}"', "Cache-Control": "no-store, private"}
    if r.sha256:
        headers["X-Content-Checksum-SHA256"] = r.sha256
    return StreamingResponse(await get_storage().stream(r.object_key), media_type="application/pdf", headers=headers)


@admin_router.post("/entitlements/{entitlement_id}/status", response_model=EntitlementOut)
async def set_status(entitlement_id: uuid.UUID, body: EntitlementStatusIn,
               principal: Principal = Depends(require_permission("entitlements.manage")),
               db: AsyncSession = Depends(get_db)) -> EntitlementOut:
    e = await service.set_entitlement_status(db, principal.user.id, entitlement_id, body.status, body.reason)
    return (await service.entitlements_out(db, [e]))[0]


@admin_router.get("/entitlements", response_model=Page[EntitlementAdminOut])
async def list_entitlements(params: PageParams = Depends(), user_id: uuid.UUID | None = None,
                      order_id: uuid.UUID | None = None, product_id: uuid.UUID | None = None,
                      status: Literal["ACTIVE", "REVOKED"] | None = None,
                      watermark_status: Literal["PENDING", "READY"] | None = None,
                      awaiting_file: bool | None = None,
                      principal: Principal = Depends(require_permission("entitlements.read")),
                      db: AsyncSession = Depends(get_db)):
    return await service.list_entitlements(db, params, user_id=user_id, order_id=order_id, product_id=product_id,
                                     status=status, watermark_status=watermark_status, awaiting_file=awaiting_file)


@admin_router.get("/entitlements/{entitlement_id}", response_model=EntitlementAdminOut)
async def get_entitlement(entitlement_id: uuid.UUID, principal: Principal = Depends(require_permission("entitlements.read")),
                    db: AsyncSession = Depends(get_db)):
    return await service.get_entitlement_admin(db, entitlement_id)


@admin_router.post("/entitlements/{entitlement_id}/extra-downloads", response_model=EntitlementAdminOut)
async def extra_downloads(entitlement_id: uuid.UUID, body: ExtraDownloadsIn,
                    principal: Principal = Depends(require_permission("entitlements.manage")),
                    db: AsyncSession = Depends(get_db)):
    return await service.grant_extra_downloads(db, principal.user.id, entitlement_id, body.additional, body.reason)


@admin_router.post("/entitlements/{entitlement_id}/regenerate", response_model=EntitlementAdminOut, status_code=202)
async def regenerate(entitlement_id: uuid.UUID, principal: Principal = Depends(require_permission("entitlements.manage")),
               db: AsyncSession = Depends(get_db)):
    return await service.regenerate_watermark(db, principal.user.id, entitlement_id)


@admin_router.get("/downloads/events", response_model=Page[DownloadEventOut])
async def download_events(params: PageParams = Depends(), user_id: uuid.UUID | None = None,
                    event: Literal["GRANT_ISSUED", "REDEEMED", "DENIED", "GRANT_EXPIRED"] | None = None,
                    principal: Principal = Depends(require_permission("audit.read")),
                    db: AsyncSession = Depends(get_db)):
    return await service.list_download_events(db, params, user_id=user_id, event=event)
