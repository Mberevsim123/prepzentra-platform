from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_principal
from app.core.rate_limit import client_ip, rate_limit
from app.modules.operations import service
from app.modules.operations.schemas import ConsentIn, DataExportOut, DeletionRequestIn, SupportIn, SupportOut

health_router = APIRouter(tags=["operations"])
router = APIRouter(tags=["account"])


@health_router.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "alive"}


@health_router.get("/health/ready")
async def ready(db: AsyncSession = Depends(get_db)) -> JSONResponse:
    result = await service.readiness(db)
    return JSONResponse(result, status_code=200 if result["status"] == "ready" else 503)


@router.get("/me/consents")
async def my_consents(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    return await service.latest_consents(db, principal.user.id)


@router.post("/me/consents")
async def set_consent(body: ConsentIn, request: Request, principal: Principal = Depends(require_principal),
                db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    return await service.set_consent(db, principal.user.id, body.purpose, body.granted, client_ip(request))


@router.post("/support/requests", response_model=SupportOut, status_code=201,
             dependencies=[Depends(rate_limit("support", 10, 3600, by="user"))])
async def create_support_request(body: SupportIn, principal: Principal = Depends(require_principal),
                           db: AsyncSession = Depends(get_db)):
    return await service.create_support_request(db, principal.user.id, body.model_dump())


@router.get("/me/support/requests", response_model=list[SupportOut])
async def my_support_requests(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)):
    return await service.my_support_requests(db, principal.user.id)


@router.get("/me/data-export", response_model=DataExportOut,
            dependencies=[Depends(rate_limit("data_export", 5, 3600, by="user"))])
async def data_export(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)):
    """Machine-readable copy of the personal data held about the requesting user (data access right)."""
    return await service.data_export(db, principal.user.id)


@router.post("/me/deletion-request", status_code=202, response_model=SupportOut)
async def deletion_request(body: DeletionRequestIn, principal: Principal = Depends(require_principal),
                     db: AsyncSession = Depends(get_db)):
    return await service.request_deletion(db, principal.user.id, body.confirm, body.reason)
