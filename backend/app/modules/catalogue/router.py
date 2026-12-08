"""HTTP endpoints for public catalogue browsing and administrator CRUD."""

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.catalogue import schemas, service
from app.modules.catalogue.models import Category, Employer, Institution, Product
from app.modules.identity.router import context

router = APIRouter(prefix="/api/v1", tags=["catalogue"])


def taxonomy_routes(path, model, input_type, output_type):
    def public_list(
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(20, ge=1, le=100),
        db: Session = Depends(get_db),
    ):
        return service.list_items(db, model, offset, limit)

    def admin_list(
        request: Request,
        offset: int = Query(0, ge=0, le=10000),
        limit: int = Query(20, ge=1, le=100),
        db: Session = Depends(get_db),
    ):
        service.authorize_read(db, context(request))
        return service.list_items(db, model, offset, limit)

    def admin_get(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
        service.authorize_read(db, context(request))
        return service.require_item(db, model, item_id)

    def create(body: input_type, request: Request, db: Session = Depends(get_db)):
        return service.save(db, model, body, context(request))

    def update(
        item_id: uuid.UUID, body: input_type, request: Request, db: Session = Depends(get_db)
    ):
        return service.save(db, model, body, context(request), item_id)

    def delete(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
        return service.remove(db, model, item_id, context(request))

    router.add_api_route(
        f"/{path}",
        public_list,
        methods=["GET"],
        response_model=list[output_type],
        name=f"list_{path}",
    )
    router.add_api_route(
        f"/admin/{path}",
        admin_list,
        methods=["GET"],
        response_model=list[output_type],
        name=f"admin_list_{path}",
    )
    router.add_api_route(
        f"/admin/{path}/{{item_id}}",
        admin_get,
        methods=["GET"],
        response_model=output_type,
        name=f"admin_get_{path}",
    )
    router.add_api_route(
        f"/admin/{path}",
        create,
        methods=["POST"],
        status_code=201,
        response_model=output_type,
        name=f"create_{path}",
    )
    router.add_api_route(
        f"/admin/{path}/{{item_id}}",
        update,
        methods=["PUT"],
        response_model=output_type,
        name=f"update_{path}",
    )
    router.add_api_route(
        f"/admin/{path}/{{item_id}}", delete, methods=["DELETE"], name=f"delete_{path}"
    )


taxonomy_routes("categories", Category, schemas.CategoryInput, schemas.CategoryOutput)
taxonomy_routes("institutions", Institution, schemas.OrganisationInput, schemas.OrganisationOutput)
taxonomy_routes("employers", Employer, schemas.OrganisationInput, schemas.OrganisationOutput)


@router.get("/products", response_model=list[schemas.ProductOutput])
def products(
    offset: int = Query(0, ge=0, le=10000),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return service.list_items(db, Product, offset, limit, public=True)


@router.get("/products/{slug}", response_model=schemas.ProductOutput)
def product(slug: str, db: Session = Depends(get_db)):
    return service.product_by_slug(db, slug)


@router.get("/admin/products", response_model=list[schemas.ProductOutput])
def admin_products(
    request: Request,
    offset: int = Query(0, ge=0, le=10000),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    service.authorize_read(db, context(request))
    return service.list_items(db, Product, offset, limit)


@router.get("/admin/products/{item_id}", response_model=schemas.ProductOutput)
def admin_product(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    service.authorize_read(db, context(request))
    return service.require_item(db, Product, item_id)


@router.post("/admin/products", status_code=201, response_model=schemas.ProductOutput)
def create_product(body: schemas.ProductInput, request: Request, db: Session = Depends(get_db)):
    return service.save(db, Product, body, context(request))


@router.put("/admin/products/{item_id}", response_model=schemas.ProductOutput)
def update_product(
    item_id: uuid.UUID, body: schemas.ProductInput, request: Request, db: Session = Depends(get_db)
):
    return service.save(db, Product, body, context(request), item_id)


@router.delete("/admin/products/{item_id}")
def delete_product(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.remove(db, Product, item_id, context(request))


@router.post("/admin/products/{item_id}/submit", response_model=schemas.ProductOutput)
def submit(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.transition(db, item_id, "submit", context(request))


@router.post("/admin/products/{item_id}/draft", response_model=schemas.ProductOutput)
def draft(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.transition(db, item_id, "draft", context(request))


@router.post("/admin/products/{item_id}/publish", response_model=schemas.ProductOutput)
def publish(item_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    return service.transition(db, item_id, "publish", context(request))


@router.post("/admin/products/{item_id}/rights", status_code=201)
def rights(
    item_id: uuid.UUID, body: schemas.RightsInput, request: Request, db: Session = Depends(get_db)
):
    return service.record_rights(db, item_id, body, context(request))
