import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.modules.catalogue.files import schemas, service
from app.modules.identity.errors import IdentityError
from app.modules.identity.router import context

router = APIRouter(prefix="/api/v1/admin/files", tags=["catalogue files"])


@router.post(
    "/uploads",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload(product_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    request_context = context(request)
    actor_id = await run_in_threadpool(service.authorize_upload, request_context, db)
    if (
        request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        != "application/pdf"
    ):
        raise IdentityError(415, "Expected application/pdf")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > service.MAX_PDF_SIZE:
            raise IdentityError(413, "PDF exceeds size limit")
        body.extend(chunk)
    return await run_in_threadpool(
        service.intake, bytes(body), product_id, actor_id, request_context, db
    )


@router.post("/{file_id}/retry", status_code=202)
def retry(file_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.retry_failed(file_id, context(request), db)


@router.get("", response_model=list[schemas.FileMetadata])
def list_files(
    product_id: uuid.UUID,
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return service.list_metadata(product_id, offset, limit, context(request), db)


@router.get("/{file_id}", response_model=schemas.FileMetadata)
def get_file(file_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.get_metadata(file_id, context(request), db)
