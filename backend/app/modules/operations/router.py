from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import Principal, require_principal
from app.core.rate_limit import client_ip, rate_limit
from app.modules.operations import service
from app.modules.operations.schemas import ConsentIn, DataExportOut, DeletionRequestIn, SupportIn, SupportOut

health_router = APIRouter(tags=["operations"])
router = APIRouter(tags=["account"])


@health_router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "alive"}


@health_router.get("/health/ready")
def ready(db: Session = Depends(get_db)) -> JSONResponse:
    result = service.readiness(db)
    return JSONResponse(result, status_code=200 if result["status"] == "ready" else 503)


@router.get("/me/consents")
def my_consents(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)) -> dict[str, bool]:
    return service.latest_consents(db, principal.user.id)


@router.post("/me/consents")
def set_consent(body: ConsentIn, request: Request, principal: Principal = Depends(require_principal),
                db: Session = Depends(get_db)) -> dict[str, bool]:
    return service.set_consent(db, principal.user.id, body.purpose, body.granted, client_ip(request))


@router.post("/support/requests", response_model=SupportOut, status_code=201,
             dependencies=[Depends(rate_limit("support", 10, 3600, by="user"))])
def create_support_request(body: SupportIn, principal: Principal = Depends(require_principal),
                           db: Session = Depends(get_db)):
    return service.create_support_request(db, principal.user.id, body.model_dump())


@router.get("/me/support/requests", response_model=list[SupportOut])
def my_support_requests(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    return service.my_support_requests(db, principal.user.id)


@router.get("/me/data-export", response_model=DataExportOut,
            dependencies=[Depends(rate_limit("data_export", 5, 3600, by="user"))])
def data_export(principal: Principal = Depends(require_principal), db: Session = Depends(get_db)):
    """Machine-readable copy of the personal data held about the requesting user (data access right)."""
    return service.data_export(db, principal.user.id)


@router.post("/me/deletion-request", status_code=202, response_model=SupportOut)
def deletion_request(body: DeletionRequestIn, principal: Principal = Depends(require_principal),
                     db: Session = Depends(get_db)):
    return service.request_deletion(db, principal.user.id, body.confirm, body.reason)
