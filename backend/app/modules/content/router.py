from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.rate_limit import rate_limit
from app.core.schemas import Page as PageResult
from app.core.schemas import PageParams
from app.modules.content import service
from app.modules.content.models import ContentStatus
from app.modules.content.schemas import (
    JobAdminOut,
    JobCategoryIn,
    JobCategoryOut,
    JobIn,
    JobPublicOut,
    JobUpdate,
    PageIn,
    PageOut,
    PageUpdate,
    PublishIn,
    RevisionOut,
)

Slug = Path(max_length=220, pattern=r"^[a-z0-9-]+$")

router = APIRouter(tags=["recruitment & content"])
admin_router = APIRouter(prefix="/admin", tags=["admin: content"])


@router.get("/jobs", response_model=PageResult[JobPublicOut], dependencies=[Depends(rate_limit("jobs", 300, 60))])
async def list_jobs(
    params: PageParams = Depends(),
    q: str | None = Query(None, min_length=2, max_length=100),
    employer: str | None = Query(None, max_length=220),
    category: str | None = Query(None, max_length=140),
    state: str | None = Query(None, max_length=40),
    employment_type: str | None = Query(None, max_length=32),
    include_expired: bool = False,
    sort: Literal["published_at", "-published_at", "application_deadline", "-application_deadline", "title"] | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await service.list_public_jobs(db, params, q=q, employer=employer, category=category, state=state,
                                    employment_type=employment_type, include_expired=include_expired, sort=sort)


@router.get("/jobs/{slug}", response_model=JobPublicOut)
async def get_job(slug: str = Slug, db: AsyncSession = Depends(get_db)):
    return await service.job_out(db, await service.get_public_job(db, slug))


@router.get("/job-categories", response_model=list[JobCategoryOut])
async def job_categories(db: AsyncSession = Depends(get_db)):
    return await service.list_job_categories(db)


@router.get("/pages/{slug}", response_model=PageOut)
async def get_page(slug: str = Path(max_length=140, pattern=r"^[a-z0-9-]+$"), db: AsyncSession = Depends(get_db)):
    return await service.get_published_page(db, slug)


# ============================================================================ admin
@admin_router.get("/jobs", response_model=PageResult[JobAdminOut])
async def admin_jobs(params: PageParams = Depends(),
               status: Literal["DRAFT", "SCHEDULED", "PUBLISHED", "EXPIRED", "ARCHIVED"] | None = None,
               q: str | None = Query(None, max_length=100),
               principal: Principal = Depends(require_permission("jobs.create")), db: AsyncSession = Depends(get_db)):
    return await service.list_admin_jobs(db, params, status=status, q=q)


@admin_router.post("/jobs", response_model=JobAdminOut, status_code=201)
async def create_job(body: JobIn, principal: Principal = Depends(require_permission("jobs.create")), db: AsyncSession = Depends(get_db)):
    return await service.job_out(db, await service.create_job(db, principal.user.id, body.model_dump()), admin=True)


@admin_router.get("/jobs/{job_id}", response_model=JobAdminOut)
async def admin_get_job(job_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.create")),
                  db: AsyncSession = Depends(get_db)):
    return await service.job_out(db, await service.get_job(db, job_id), admin=True)


@admin_router.patch("/jobs/{job_id}", response_model=JobAdminOut)
async def update_job(job_id: uuid.UUID, body: JobUpdate, principal: Principal = Depends(require_permission("jobs.create")),
               db: AsyncSession = Depends(get_db)):
    job = await service.update_job(db, principal.user.id, principal.permissions, job_id, body.model_dump(exclude_unset=True))
    return await service.job_out(db, job, admin=True)


@admin_router.post("/jobs/{job_id}/publish", response_model=JobAdminOut)
async def publish_job(job_id: uuid.UUID, body: PublishIn | None = None,
                principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    job = await service.publish_job(db, principal.user.id, job_id, body.publish_at if body else None)
    return await service.job_out(db, job, admin=True)


@admin_router.post("/jobs/{job_id}/archive", response_model=JobAdminOut)
async def archive_job(job_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.publish")),
                db: AsyncSession = Depends(get_db)):
    return await service.job_out(db, await service.archive_job(db, principal.user.id, job_id), admin=True)


@admin_router.get("/jobs/{job_id}/revisions", response_model=list[RevisionOut])
async def job_revisions(job_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.create")),
                  db: AsyncSession = Depends(get_db)):
    return await service.revisions(db, "job", job_id)


@admin_router.get("/job-categories", response_model=list[JobCategoryOut])
async def admin_job_categories(principal: Principal = Depends(require_permission("jobs.create")),
                         db: AsyncSession = Depends(get_db)):
    return await service.list_job_categories(db)


@admin_router.patch("/job-categories/{category_id}", response_model=JobCategoryOut)
async def rename_job_category(category_id: uuid.UUID, body: JobCategoryIn,
                        principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    return await service.rename_job_category(db, principal.user.id, category_id, body.name)


@admin_router.post("/job-categories", response_model=JobCategoryOut, status_code=201)
async def create_job_category(body: JobCategoryIn, principal: Principal = Depends(require_permission("jobs.publish")),
                        db: AsyncSession = Depends(get_db)):
    return await service.create_job_category(db, principal.user.id, body.name)


@admin_router.get("/pages", response_model=list[PageOut])
async def admin_pages(principal: Principal = Depends(require_permission("pages.manage")), db: AsyncSession = Depends(get_db)):
    return await service.list_pages(db)


@admin_router.post("/pages", response_model=PageOut, status_code=201)
async def create_page(body: PageIn, principal: Principal = Depends(require_permission("pages.manage")), db: AsyncSession = Depends(get_db)):
    return await service.create_page(db, principal.user.id, body.model_dump())


@admin_router.patch("/pages/{page_id}", response_model=PageOut)
async def update_page(page_id: uuid.UUID, body: PageUpdate, principal: Principal = Depends(require_permission("pages.manage")),
                db: AsyncSession = Depends(get_db)):
    return await service.update_page(db, principal.user.id, principal.permissions, page_id, body.model_dump(exclude_unset=True))


@admin_router.post("/pages/{page_id}/publish", response_model=PageOut)
async def publish_page(page_id: uuid.UUID, principal: Principal = Depends(require_permission("pages.publish")),
                 db: AsyncSession = Depends(get_db)):
    return await service.set_page_status(db, principal.user.id, page_id, ContentStatus.PUBLISHED)


@admin_router.post("/pages/{page_id}/archive", response_model=PageOut)
async def archive_page(page_id: uuid.UUID, principal: Principal = Depends(require_permission("pages.publish")),
                 db: AsyncSession = Depends(get_db)):
    return await service.set_page_status(db, principal.user.id, page_id, ContentStatus.ARCHIVED)


@admin_router.get("/pages/{page_id}/revisions", response_model=list[RevisionOut])
async def page_revisions(page_id: uuid.UUID, principal: Principal = Depends(require_permission("pages.manage")),
                   db: AsyncSession = Depends(get_db)):
    return await service.revisions(db, "page", page_id)


@admin_router.delete("/jobs/{job_id}", status_code=204)
async def delete_job(job_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.publish")),
               db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_job(db, principal.user.id, job_id)


@admin_router.delete("/job-categories/{category_id}", status_code=204)
async def delete_job_category(category_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.publish")),
                        db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_job_category(db, principal.user.id, category_id)


@admin_router.delete("/pages/{page_id}", status_code=204)
async def delete_page(page_id: uuid.UUID, principal: Principal = Depends(require_permission("pages.publish")),
                db: AsyncSession = Depends(get_db)) -> None:
    await service.delete_page(db, principal.user.id, page_id)
