"""HTTP adapters for content operations."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.content import schemas, service
from app.modules.content.models import Job, Page
from app.modules.identity.router import context

router = APIRouter(prefix="/api/v1", tags=["content"])


@router.get("/jobs", response_model=list[schemas.JobOutput])
def list_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    db: Session = Depends(get_db),
):
    return service.list_jobs(db, limit, offset, q)


@router.get("/jobs/{slug}", response_model=schemas.JobOutput)
def get_job(slug: str, db: Session = Depends(get_db)):
    return service.get_job(db, slug)


@router.get("/pages/{slug}", response_model=schemas.PageOutput)
def get_page(slug: str, db: Session = Depends(get_db)):
    return service.get_page(db, slug)


@router.get("/admin/jobs", response_model=list[schemas.JobOutput])
def list_admin_jobs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    return service.admin_list(db, context(request), Job, limit, offset)


@router.post("/admin/jobs", status_code=201, response_model=schemas.JobOutput)
def create_job(body: schemas.JobInput, request: Request, db: Session = Depends(get_db)):
    return service.create(db, context(request), body)


@router.get("/admin/jobs/{item_id}", response_model=schemas.JobOutput)
def get_admin_job(item_id: UUID, request: Request, db: Session = Depends(get_db)):
    return service.admin_get(db, context(request), Job, item_id)


@router.put("/admin/jobs/{item_id}", response_model=schemas.JobOutput)
def update_job(
    item_id: UUID, body: schemas.JobInput, request: Request, db: Session = Depends(get_db)
):
    return service.update(db, context(request), Job, item_id, body)


@router.delete("/admin/jobs/{item_id}", status_code=204)
def delete_job(item_id: UUID, request: Request, db: Session = Depends(get_db)):
    service.remove(db, context(request), Job, item_id)
    return Response(status_code=204)


@router.post("/admin/jobs/{item_id}/workflow", response_model=schemas.JobOutput)
def job_workflow(
    item_id: UUID, body: schemas.WorkflowInput, request: Request, db: Session = Depends(get_db)
):
    return service.transition(db, context(request), Job, item_id, body.action)


@router.get("/admin/pages", response_model=list[schemas.PageOutput])
def list_admin_pages(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    db: Session = Depends(get_db),
):
    return service.admin_list(db, context(request), Page, limit, offset)


@router.post("/admin/pages", status_code=201, response_model=schemas.PageOutput)
def create_page(body: schemas.PageInput, request: Request, db: Session = Depends(get_db)):
    return service.create(db, context(request), body)


@router.get("/admin/pages/{item_id}", response_model=schemas.PageOutput)
def get_admin_page(item_id: UUID, request: Request, db: Session = Depends(get_db)):
    return service.admin_get(db, context(request), Page, item_id)


@router.put("/admin/pages/{item_id}", response_model=schemas.PageOutput)
def update_page(
    item_id: UUID, body: schemas.PageInput, request: Request, db: Session = Depends(get_db)
):
    return service.update(db, context(request), Page, item_id, body)


@router.delete("/admin/pages/{item_id}", status_code=204)
def delete_page(item_id: UUID, request: Request, db: Session = Depends(get_db)):
    service.remove(db, context(request), Page, item_id)
    return Response(status_code=204)


@router.post("/admin/pages/{item_id}/workflow", response_model=schemas.PageOutput)
def page_workflow(
    item_id: UUID, body: schemas.WorkflowInput, request: Request, db: Session = Depends(get_db)
):
    return service.transition(db, context(request), Page, item_id, body.action)
