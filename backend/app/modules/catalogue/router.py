from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Path, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.exceptions import BadRequest
from app.core.rate_limit import rate_limit
from app.core.schemas import Page, PageParams
from app.integrations.storage.provider import get_storage
from app.modules.catalogue import service
from app.modules.catalogue.schemas import (
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    EmployerIn,
    EmployerOut,
    EmployerUpdate,
    FileOut,
    FileRejectIn,
    InstitutionIn,
    InstitutionOut,
    InstitutionUpdate,
    PreviewIn,
    PreviewOut,
    ProductAdminOut,
    ProductImageOut,
    ProductIn,
    ProductPublicOut,
    ProductUpdate,
    ReviewQueueOut,
    RightsIn,
    RightsOut,
    RightsReviewIn,
)

router = APIRouter(tags=["catalogue"])
admin_router = APIRouter(prefix="/admin", tags=["admin: catalogue"])

Slug = Path(max_length=220, pattern=r"^[a-z0-9-]+$")


# ============================================================================ public
@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)):
    return service.list_active_categories(db)


@router.get("/institutions", response_model=list[InstitutionOut])
def list_institutions(db: Session = Depends(get_db)):
    return service.list_simple(db, "institution", limit=1000)


@router.get("/employers", response_model=list[EmployerOut])
def list_employers(db: Session = Depends(get_db)):
    return service.list_simple(db, "employer", limit=1000)


@router.get("/products", response_model=Page[ProductPublicOut], dependencies=[Depends(rate_limit("catalogue", 300, 60))])
def list_products(
    params: PageParams = Depends(),
    q: str | None = Query(None, min_length=2, max_length=100),
    category: str | None = Query(None, max_length=140),
    institution: str | None = Query(None, max_length=220),
    employer: str | None = Query(None, max_length=220),
    exam_type: str | None = Query(None, max_length=40),
    min_price_kobo: int | None = Query(None, ge=0),
    max_price_kobo: int | None = Query(None, ge=0),
    sort: Literal["price_kobo", "-price_kobo", "published_at", "-published_at", "title", "-title", "relevance"] | None = None,
    db: Session = Depends(get_db),
):
    return service.list_public_products(db, params, q=q, category=category, institution=institution, employer=employer,
                                        exam_type=exam_type, min_price=min_price_kobo, max_price=max_price_kobo,
                                        sort=sort)


@router.get("/products/{slug}", response_model=ProductPublicOut)
def get_product(slug: str = Slug, db: Session = Depends(get_db)):
    return service.product_out(db, service.get_published_product(db, slug))


@router.get("/products/{slug}/image", dependencies=[Depends(rate_limit("product_image", 600, 60))])
def get_product_image(slug: str = Slug, db: Session = Depends(get_db)) -> StreamingResponse:
    img = service.public_image(db, slug)
    headers = {"Cache-Control": "public, max-age=86400", "Content-Security-Policy": "default-src 'none'",
               "Content-Disposition": "inline"}
    if img.sha256:
        headers["ETag"] = f'"{img.sha256}"'
    return StreamingResponse(get_storage().stream(img.object_key), media_type=img.content_type, headers=headers)


@router.get("/products/{slug}/previews/{preview_id}/file", dependencies=[Depends(rate_limit("preview", 60, 60))])
def get_preview_file(preview_id: uuid.UUID, slug: str = Slug, db: Session = Depends(get_db)) -> StreamingResponse:
    key = service.public_preview_key(db, slug, preview_id)
    return StreamingResponse(get_storage().stream(key), media_type="application/pdf",
                             headers={"Content-Disposition": f'inline; filename="{slug}-preview.pdf"'})


# ============================================================================ admin taxonomy
@admin_router.get("/categories", response_model=list[CategoryOut])
def admin_categories(principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.list_all_categories(db)


@admin_router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(body: CategoryIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: Session = Depends(get_db)):
    return service.create_category(db, principal.user.id, body.model_dump())


@admin_router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, body: CategoryUpdate,
                    principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.update_category(db, principal.user.id, category_id, body.model_dump(exclude_unset=True))


@admin_router.get("/institutions", response_model=list[InstitutionOut])
def admin_institutions(principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.list_simple(db, "institution")


@admin_router.post("/institutions", response_model=InstitutionOut, status_code=201)
def create_institution(body: InstitutionIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                       db: Session = Depends(get_db)):
    return service.create_simple(db, principal.user.id, "institution", body.model_dump())


@admin_router.patch("/institutions/{institution_id}", response_model=InstitutionOut)
def update_institution(institution_id: uuid.UUID, body: InstitutionUpdate,
                       principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.update_simple(db, principal.user.id, "institution", institution_id, body.model_dump(exclude_unset=True))


@admin_router.get("/employers", response_model=list[EmployerOut])
def admin_employers(principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.list_simple(db, "employer")


@admin_router.post("/employers", response_model=EmployerOut, status_code=201)
def create_employer(body: EmployerIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: Session = Depends(get_db)):
    return service.create_simple(db, principal.user.id, "employer", body.model_dump())


@admin_router.patch("/employers/{employer_id}", response_model=EmployerOut)
def update_employer(employer_id: uuid.UUID, body: EmployerUpdate,
                    principal: Principal = Depends(require_permission("catalogue.manage")), db: Session = Depends(get_db)):
    return service.update_simple(db, principal.user.id, "employer", employer_id, body.model_dump(exclude_unset=True))


# ============================================================================ admin products
@admin_router.get("/products", response_model=Page[ProductAdminOut])
def admin_products(params: PageParams = Depends(),
                   status_: Literal["DRAFT", "PUBLISHED", "ARCHIVED"] | None = Query(None, alias="status"),
                   q: str | None = Query(None, max_length=100), sort: str | None = Query(None, max_length=32),
                   principal: Principal = Depends(require_permission("products.read")), db: Session = Depends(get_db)):
    return service.list_admin_products(db, params, status=status_, q=q, sort=sort)


@admin_router.post("/products", response_model=ProductAdminOut, status_code=201)
def create_product(body: ProductIn, principal: Principal = Depends(require_permission("products.create")),
                   db: Session = Depends(get_db)):
    return service.product_out(db, service.create_product(db, principal.user.id, body.model_dump()), admin=True)


@admin_router.get("/products/{product_id}", response_model=ProductAdminOut)
def admin_get_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                      db: Session = Depends(get_db)):
    return service.product_out(db, service.get_product(db, product_id), admin=True)


@admin_router.patch("/products/{product_id}", response_model=ProductAdminOut)
def update_product(product_id: uuid.UUID, body: ProductUpdate,
                   principal: Principal = Depends(require_permission("products.update")), db: Session = Depends(get_db)):
    p = service.update_product(db, principal.user.id, principal.permissions, product_id, body.model_dump(exclude_unset=True))
    return service.product_out(db, p, admin=True)


@admin_router.post("/products/{product_id}/publish", response_model=ProductAdminOut)
def publish_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: Session = Depends(get_db)):
    return service.product_out(db, service.publish_product(db, principal.user.id, product_id), admin=True)


@admin_router.post("/products/{product_id}/archive", response_model=ProductAdminOut)
def archive_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: Session = Depends(get_db)):
    return service.product_out(db, service.archive_product(db, principal.user.id, product_id), admin=True)


@admin_router.post("/products/{product_id}/restore", response_model=ProductAdminOut)
def restore_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: Session = Depends(get_db)):
    return service.product_out(db, service.restore_product(db, principal.user.id, product_id), admin=True)


@admin_router.get("/review-queue", response_model=ReviewQueueOut)
def review_queue(principal: Principal = Depends(require_permission("products.read")), db: Session = Depends(get_db)):
    """Materials awaiting a decision: files to publish or retry, rights to review, previews to approve."""
    return service.review_queue(db)


@admin_router.put("/products/{product_id}/image", response_model=ProductImageOut)
async def upload_product_image(product_id: uuid.UUID, file: UploadFile = File(...),
                               principal: Principal = Depends(require_permission("products.update")),
                               db: Session = Depends(get_db)):
    data = await file.read(settings.MAX_IMAGE_BYTES + 1)
    if len(data) > settings.MAX_IMAGE_BYTES:
        raise BadRequest("Image too large.", code="FILE_TOO_LARGE")
    return await run_in_threadpool(service.upload_image, db, principal.user.id, principal.permissions, product_id, data)


@admin_router.delete("/products/{product_id}/image", response_model=ProductAdminOut)
def delete_product_image(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.update")),
                         db: Session = Depends(get_db)):
    p = service.remove_image(db, principal.user.id, principal.permissions, product_id)
    return service.product_out(db, p, admin=True)


@admin_router.get("/products/{product_id}/files", response_model=list[FileOut])
def product_files(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                  db: Session = Depends(get_db)):
    return service.list_files(db, product_id)


@admin_router.post("/files/uploads", response_model=FileOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_file(product_id: uuid.UUID = Form(...), file: UploadFile = File(...),
                      principal: Principal = Depends(require_permission("products.create")),
                      db: Session = Depends(get_db)):
    data = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise BadRequest("File too large.", code="FILE_TOO_LARGE")
    return await run_in_threadpool(service.upload_file, db, principal.user.id, product_id, file.filename or "",
                                   file.content_type, data)


@admin_router.get("/files/{file_id}", response_model=FileOut)
def get_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
             db: Session = Depends(get_db)):
    return service.get_file(db, file_id)


@admin_router.post("/files/{file_id}/publish", response_model=FileOut)
def publish_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                 db: Session = Depends(get_db)):
    return service.publish_file(db, principal.user.id, file_id)


@admin_router.get("/files/{file_id}/content")
def review_file_content(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                        db: Session = Depends(get_db)) -> StreamingResponse:
    """Open the sanitised copy of an uploaded file for content review (audited)."""
    f = service.review_file_content(db, principal.user.id, file_id)
    return StreamingResponse(get_storage().stream(f.object_key), media_type="application/pdf",
                             headers={"Content-Disposition": f'inline; filename="{f.filename}"',
                                      "Cache-Control": "private, no-store", "X-Content-Checksum-SHA256": f.sha256 or ""})


@admin_router.post("/files/{file_id}/reject", response_model=FileOut)
def reject_file(file_id: uuid.UUID, body: FileRejectIn,
                principal: Principal = Depends(require_permission("products.publish")), db: Session = Depends(get_db)):
    return service.reject_file(db, principal.user.id, file_id, body.reason)


@admin_router.post("/files/{file_id}/rescan", response_model=FileOut, status_code=status.HTTP_202_ACCEPTED)
def rescan_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.update")),
                db: Session = Depends(get_db)):
    return service.rescan_file(db, principal.user.id, file_id)


# ============================================================================ rights & previews
@admin_router.post("/products/{product_id}/rights", response_model=RightsOut, status_code=201)
def submit_rights(product_id: uuid.UUID, body: RightsIn,
                  principal: Principal = Depends(require_permission("products.update")), db: Session = Depends(get_db)):
    return service.submit_rights(db, principal.user.id, product_id, body.model_dump())


@admin_router.get("/products/{product_id}/rights", response_model=list[RightsOut])
def list_rights(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                db: Session = Depends(get_db)):
    return service.list_rights(db, product_id)


@admin_router.post("/rights/{rights_id}/review", response_model=RightsOut)
def review_rights(rights_id: uuid.UUID, body: RightsReviewIn,
                  principal: Principal = Depends(require_permission("products.publish")), db: Session = Depends(get_db)):
    return service.review_rights(db, principal.user.id, rights_id, body.decision, body.note)


@admin_router.post("/products/{product_id}/previews", response_model=PreviewOut, status_code=201)
def create_preview(product_id: uuid.UUID, body: PreviewIn,
                   principal: Principal = Depends(require_permission("products.update")), db: Session = Depends(get_db)):
    return service.preview_out(service.create_preview(db, principal.user.id, product_id, body.model_dump()))


@admin_router.post("/previews/{preview_id}/approve", response_model=PreviewOut)
def approve_preview(preview_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: Session = Depends(get_db)):
    return service.preview_out(service.approve_preview(db, principal.user.id, preview_id))


@admin_router.get("/products/{product_id}/previews", response_model=list[PreviewOut])
def list_previews(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                  db: Session = Depends(get_db)):
    return service.list_previews(db, product_id)


@admin_router.post("/previews/{preview_id}/withdraw", response_model=PreviewOut)
def withdraw_preview(preview_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                     db: Session = Depends(get_db)):
    return service.preview_out(service.withdraw_preview(db, principal.user.id, preview_id))
