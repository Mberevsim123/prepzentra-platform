from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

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
    MediaPage,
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
from app.modules.identity.permissions import SUPER_ADMIN

router = APIRouter(tags=["catalogue"])
admin_router = APIRouter(prefix="/admin", tags=["admin: catalogue"])

Slug = Path(max_length=220, pattern=r"^[a-z0-9-]+$")


# ============================================================================ public
@router.get("/stats")
async def public_stats(db: AsyncSession = Depends(get_db)) -> dict[str, int]:
    """Real, aggregate-only platform figures for the homepage. No personal data; the site decides what to show."""
    return await service.public_stats(db)


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(db: AsyncSession = Depends(get_db)):
    return await service.list_active_categories(db)


@router.get("/institutions", response_model=list[InstitutionOut])
async def list_institutions(db: AsyncSession = Depends(get_db)):
    return await service.list_simple(db, "institution", limit=1000)


@router.get("/employers", response_model=list[EmployerOut])
async def list_employers(db: AsyncSession = Depends(get_db)):
    return await service.list_simple(db, "employer", limit=1000)


@router.get("/products", response_model=Page[ProductPublicOut], dependencies=[Depends(rate_limit("catalogue", 300, 60))])
async def list_products(
    params: PageParams = Depends(),
    q: str | None = Query(None, min_length=2, max_length=100),
    category: str | None = Query(None, max_length=140),
    institution: str | None = Query(None, max_length=220),
    employer: str | None = Query(None, max_length=220),
    exam_type: str | None = Query(None, max_length=40),
    min_price_kobo: int | None = Query(None, ge=0),
    max_price_kobo: int | None = Query(None, ge=0),
    sort: Literal["price_kobo", "-price_kobo", "published_at", "-published_at", "updated_at", "-updated_at", "title", "-title", "relevance"] | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await service.list_public_products(db, params, q=q, category=category, institution=institution, employer=employer,
                                        exam_type=exam_type, min_price=min_price_kobo, max_price=max_price_kobo,
                                        sort=sort)


@router.get("/products/{slug}", response_model=ProductPublicOut)
async def get_product(slug: str = Slug, db: AsyncSession = Depends(get_db)):
    return await service.product_out(db, await service.get_published_product(db, slug))


@router.get("/products/{slug}/image", dependencies=[Depends(rate_limit("product_image", 600, 60))])
async def get_product_image(request: Request, slug: str = Slug, w: int | None = Query(default=None),
                            v: str | None = Query(default=None, max_length=64),
                            db: AsyncSession = Depends(get_db)) -> Response:
    img = await service.public_image(db, slug, w)
    # A versioned URL (?v=<content hash>) never changes content, so it is cached for a year; unversioned for a day.
    cache = "public, max-age=31536000, immutable" if v else "public, max-age=86400"
    headers = {"Cache-Control": cache, "Content-Security-Policy": "default-src 'none'", "Content-Disposition": "inline"}
    if img.sha256:
        etag = f'"{img.sha256}"'
        headers["ETag"] = etag
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
    return StreamingResponse(await get_storage().stream(img.object_key), media_type=img.content_type, headers=headers)


@router.get("/products/{slug}/previews/{preview_id}/pages/{page}", dependencies=[Depends(rate_limit("preview", 120, 60))])
async def get_preview_page(request: Request, preview_id: uuid.UUID, page: int = Path(ge=1, le=50), slug: str = Slug,
                           db: AsyncSession = Depends(get_db)) -> Response:
    """A free-preview page as an image. The preview PDF itself is never served publicly (view, don't download)."""
    img = await service.preview_page_image(db, slug, preview_id, page)
    headers = {"Cache-Control": "public, max-age=86400", "Content-Security-Policy": "default-src 'none'",
               "Content-Disposition": "inline", "ETag": f'"{img.sha256}"'}
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return StreamingResponse(await get_storage().stream(img.object_key), media_type=img.content_type, headers=headers)


# ============================================================================ admin taxonomy

def _direct(principal: Principal) -> bool:
    """Super admin one-step publishing (see SUPER_ADMIN_DIRECT_PUBLISH); every other role keeps maker-checker."""
    return settings.SUPER_ADMIN_DIRECT_PUBLISH and SUPER_ADMIN in principal.roles

@admin_router.get("/categories", response_model=list[CategoryOut])
async def admin_categories(principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.list_all_categories(db)


@admin_router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(body: CategoryIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: AsyncSession = Depends(get_db)):
    return await service.create_category(db, principal.user.id, body.model_dump())


@admin_router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(category_id: uuid.UUID, body: CategoryUpdate,
                    principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.update_category(db, principal.user.id, category_id, body.model_dump(exclude_unset=True))


@admin_router.get("/institutions", response_model=list[InstitutionOut])
async def admin_institutions(principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.list_simple(db, "institution")


@admin_router.post("/institutions", response_model=InstitutionOut, status_code=201)
async def create_institution(body: InstitutionIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                       db: AsyncSession = Depends(get_db)):
    return await service.create_simple(db, principal.user.id, "institution", body.model_dump())


@admin_router.patch("/institutions/{institution_id}", response_model=InstitutionOut)
async def update_institution(institution_id: uuid.UUID, body: InstitutionUpdate,
                       principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.update_simple(db, principal.user.id, "institution", institution_id, body.model_dump(exclude_unset=True))


@admin_router.get("/employers", response_model=list[EmployerOut])
async def admin_employers(principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.list_simple(db, "employer")


@admin_router.post("/employers", response_model=EmployerOut, status_code=201)
async def create_employer(body: EmployerIn, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: AsyncSession = Depends(get_db)):
    return await service.create_simple(db, principal.user.id, "employer", body.model_dump())


@admin_router.patch("/employers/{employer_id}", response_model=EmployerOut)
async def update_employer(employer_id: uuid.UUID, body: EmployerUpdate,
                    principal: Principal = Depends(require_permission("catalogue.manage")), db: AsyncSession = Depends(get_db)):
    return await service.update_simple(db, principal.user.id, "employer", employer_id, body.model_dump(exclude_unset=True))


# ============================================================================ admin products
@admin_router.get("/products", response_model=Page[ProductAdminOut])
async def admin_products(params: PageParams = Depends(),
                   status_: Literal["DRAFT", "PUBLISHED", "ARCHIVED"] | None = Query(None, alias="status"),
                   q: str | None = Query(None, max_length=100), sort: str | None = Query(None, max_length=32),
                   principal: Principal = Depends(require_permission("products.read")), db: AsyncSession = Depends(get_db)):
    return await service.list_admin_products(db, params, status=status_, q=q, sort=sort)


@admin_router.post("/products", response_model=ProductAdminOut, status_code=201)
async def create_product(body: ProductIn, principal: Principal = Depends(require_permission("products.create")),
                   db: AsyncSession = Depends(get_db)):
    return await service.product_out(db, await service.create_product(db, principal.user.id, body.model_dump()), admin=True)


@admin_router.get("/products/{product_id}", response_model=ProductAdminOut)
async def admin_get_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                      db: AsyncSession = Depends(get_db)):
    return await service.product_out(db, await service.get_product(db, product_id), admin=True)


@admin_router.patch("/products/{product_id}", response_model=ProductAdminOut)
async def update_product(product_id: uuid.UUID, body: ProductUpdate,
                   principal: Principal = Depends(require_permission("products.update")), db: AsyncSession = Depends(get_db)):
    p = await service.update_product(db, principal.user.id, principal.permissions, product_id, body.model_dump(exclude_unset=True))
    return await service.product_out(db, p, admin=True)


@admin_router.post("/products/{product_id}/publish", response_model=ProductAdminOut)
async def publish_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: AsyncSession = Depends(get_db)):
    p = await service.publish_product(db, principal.user.id, product_id, direct=_direct(principal))
    return await service.product_out(db, p, admin=True)


@admin_router.post("/products/{product_id}/archive", response_model=ProductAdminOut)
async def archive_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: AsyncSession = Depends(get_db)):
    return await service.product_out(db, await service.archive_product(db, principal.user.id, product_id), admin=True)


@admin_router.post("/products/{product_id}/restore", response_model=ProductAdminOut)
async def restore_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: AsyncSession = Depends(get_db)):
    return await service.product_out(db, await service.restore_product(db, principal.user.id, product_id), admin=True)


@admin_router.get("/review-queue", response_model=ReviewQueueOut)
async def review_queue(principal: Principal = Depends(require_permission("products.read")), db: AsyncSession = Depends(get_db)):
    """Materials awaiting a decision: files to publish or retry, rights to review, previews to approve."""
    return await service.review_queue(db)


@admin_router.put("/products/{product_id}/image", response_model=ProductImageOut)
async def upload_product_image(product_id: uuid.UUID, file: UploadFile = File(...),
                               principal: Principal = Depends(require_permission("products.update")),
                               db: AsyncSession = Depends(get_db)):
    data = await file.read(settings.MAX_IMAGE_BYTES + 1)
    if len(data) > settings.MAX_IMAGE_BYTES:
        raise BadRequest("Image too large.", code="FILE_TOO_LARGE")
    return await service.upload_image(db, principal.user.id, principal.permissions, product_id, data)


@admin_router.delete("/products/{product_id}/image", response_model=ProductAdminOut)
async def delete_product_image(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.update")),
                         db: AsyncSession = Depends(get_db)):
    p = await service.remove_image(db, principal.user.id, principal.permissions, product_id)
    return await service.product_out(db, p, admin=True)


@admin_router.get("/previews/{preview_id}/file")
async def admin_preview_file(preview_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                             db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    key = await service.admin_preview_key(db, preview_id)
    return StreamingResponse(await get_storage().stream(key), media_type="application/pdf",
                             headers={"Content-Disposition": "inline", "Cache-Control": "private, no-store"})


@admin_router.get("/products/{product_id}/files", response_model=list[FileOut])
async def product_files(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                  db: AsyncSession = Depends(get_db)):
    return await service.list_files(db, product_id)


@admin_router.post("/files/uploads", response_model=FileOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_file(product_id: uuid.UUID = Form(...), file: UploadFile = File(...),
                      principal: Principal = Depends(require_permission("products.create")),
                      db: AsyncSession = Depends(get_db)):
    data = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise BadRequest("File too large.", code="FILE_TOO_LARGE")
    return await service.upload_file(db, principal.user.id, product_id, file.filename or "", file.content_type, data)


@admin_router.get("/files/{file_id}", response_model=FileOut)
async def get_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
             db: AsyncSession = Depends(get_db)):
    return await service.get_file(db, file_id)


@admin_router.post("/files/{file_id}/publish", response_model=FileOut)
async def publish_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                 db: AsyncSession = Depends(get_db)):
    return await service.publish_file(db, principal.user.id, file_id, direct=_direct(principal))


@admin_router.get("/files/{file_id}/content")
async def review_file_content(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                        db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    """Open the sanitised copy of an uploaded file for content review (audited)."""
    f = await service.review_file_content(db, principal.user.id, file_id)
    return StreamingResponse(await get_storage().stream(f.object_key), media_type="application/pdf",
                             headers={"Content-Disposition": f'inline; filename="{f.filename}"',
                                      "Cache-Control": "private, no-store", "X-Content-Checksum-SHA256": f.sha256 or ""})


@admin_router.post("/files/{file_id}/reject", response_model=FileOut)
async def reject_file(file_id: uuid.UUID, body: FileRejectIn,
                principal: Principal = Depends(require_permission("products.publish")), db: AsyncSession = Depends(get_db)):
    return await service.reject_file(db, principal.user.id, file_id, body.reason)


@admin_router.post("/files/{file_id}/rescan", response_model=FileOut, status_code=status.HTTP_202_ACCEPTED)
async def rescan_file(file_id: uuid.UUID, principal: Principal = Depends(require_permission("products.update")),
                db: AsyncSession = Depends(get_db)):
    return await service.rescan_file(db, principal.user.id, file_id)


# ============================================================================ rights & previews
@admin_router.post("/products/{product_id}/rights", response_model=RightsOut, status_code=201)
async def submit_rights(product_id: uuid.UUID, body: RightsIn,
                  principal: Principal = Depends(require_permission("products.update")), db: AsyncSession = Depends(get_db)):
    return await service.submit_rights(db, principal.user.id, product_id, body.model_dump())


@admin_router.get("/products/{product_id}/rights", response_model=list[RightsOut])
async def list_rights(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                db: AsyncSession = Depends(get_db)):
    return await service.list_rights(db, product_id)


@admin_router.post("/rights/{rights_id}/review", response_model=RightsOut)
async def review_rights(rights_id: uuid.UUID, body: RightsReviewIn,
                  principal: Principal = Depends(require_permission("products.publish")), db: AsyncSession = Depends(get_db)):
    return await service.review_rights(db, principal.user.id, rights_id, body.decision, body.note, direct=_direct(principal))


@admin_router.post("/products/{product_id}/previews", response_model=PreviewOut, status_code=201)
async def create_preview(product_id: uuid.UUID, body: PreviewIn,
                   principal: Principal = Depends(require_permission("products.update")), db: AsyncSession = Depends(get_db)):
    return service.preview_out(await service.create_preview(db, principal.user.id, product_id, body.model_dump()))


@admin_router.post("/previews/{preview_id}/approve", response_model=PreviewOut)
async def approve_preview(preview_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                    db: AsyncSession = Depends(get_db)):
    return service.preview_out(await service.approve_preview(db, principal.user.id, preview_id))


@admin_router.get("/products/{product_id}/previews", response_model=list[PreviewOut])
async def list_previews(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.read")),
                  db: AsyncSession = Depends(get_db)):
    return await service.list_previews(db, product_id)


@admin_router.post("/previews/{preview_id}/withdraw", response_model=PreviewOut)
async def withdraw_preview(preview_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                     db: AsyncSession = Depends(get_db)):
    return service.preview_out(await service.withdraw_preview(db, principal.user.id, preview_id))


@admin_router.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: uuid.UUID, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_category(db, principal.user.id, category_id)


@admin_router.delete("/institutions/{institution_id}", status_code=204)
async def delete_institution(institution_id: uuid.UUID, principal: Principal = Depends(require_permission("catalogue.manage")),
                       db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_simple(db, principal.user.id, "institution", institution_id)


@admin_router.delete("/employers/{employer_id}", status_code=204)
async def delete_employer(employer_id: uuid.UUID, principal: Principal = Depends(require_permission("catalogue.manage")),
                    db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_simple(db, principal.user.id, "employer", employer_id)


@admin_router.delete("/products/{product_id}", status_code=204)
async def delete_product(product_id: uuid.UUID, principal: Principal = Depends(require_permission("products.publish")),
                   db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_product(db, principal.user.id, product_id)


# ------------------------------------------------------------------------------------------- media library
@admin_router.get("/media", response_model=MediaPage)
async def media_library(kind: Literal["cover", "pdf", "preview"] | None = None,
                        q: str | None = Query(None, max_length=100), params: PageParams = Depends(),
                        _: Principal = Depends(require_permission("products.read")),
                        db: AsyncSession = Depends(get_db)) -> dict:
    return await service.media_library(db, params, kind=kind, q=q)


@admin_router.get("/products/{product_id}/image")
async def admin_product_image(product_id: uuid.UUID, _: Principal = Depends(require_permission("products.read")),
                              db: AsyncSession = Depends(get_db)) -> StreamingResponse:
    img = await service.admin_image(db, product_id)
    return StreamingResponse(await get_storage().stream(img.object_key), media_type=img.content_type,
                             headers={"Cache-Control": "private, no-store", "Content-Security-Policy": "default-src 'none'",
                                      "Content-Disposition": "inline"})
