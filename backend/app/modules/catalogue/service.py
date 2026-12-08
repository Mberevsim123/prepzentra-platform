"""Catalogue rules and transactions. Database operations are in repository."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.catalogue import repository as repo
from app.modules.catalogue.models import (
    Category,
    Employer,
    Institution,
    Product,
    ProductFile,
    RightsRecord,
)
from app.modules.identity.errors import IdentityError
from app.modules.identity.policies import require_permission
from app.modules.identity.service import RequestContext, audit, current_session


def authorize(db: Session, context: RequestContext, permission: str):
    session, actor = current_session(context, db)
    require_permission(db, session, permission)
    return actor


def authorize_read(db: Session, context: RequestContext):
    """Allow reviewers to inspect drafts without granting editing authority."""
    session, actor = current_session(context, db)
    try:
        require_permission(db, session, "catalogue.edit")
    except IdentityError as exc:
        if exc.status_code != 403:
            raise
        require_permission(db, session, "catalogue.publish")
    return actor


def list_items(db, kind, offset, limit, *, public=False):
    return repo.list_items(db, kind, offset, limit, public=public)


def product_by_slug(db, slug):
    result = repo.public_product_by_slug(db, slug)
    if not result:
        raise IdentityError(404, "Not found")
    return result


def require_item(db, kind, item_id, *, lock=False):
    entity = repo.get(db, kind, item_id, lock=lock)
    if not entity:
        raise IdentityError(404, "Not found")
    return entity


def validate_links(db, kind, values, current_id=None):
    if kind is Category and values.get("parent_id"):
        parent_id = values["parent_id"]
        seen = {current_id} if current_id else set()
        while parent_id:
            if parent_id in seen:
                raise IdentityError(400, "Category hierarchy cannot contain a cycle")
            seen.add(parent_id)
            category = repo.parent(db, parent_id)
            if not category:
                raise IdentityError(400, "Invalid parent category")
            parent_id = category.parent_id
    if kind is Product:
        for key, model in (
            ("category_id", Category),
            ("institution_id", Institution),
            ("employer_id", Employer),
        ):
            if values.get(key) and not repo.get(db, model, values[key]):
                raise IdentityError(400, f"Invalid {key}")


def save(db, kind, body, context, item_id=None):
    actor = authorize(db, context, "catalogue.edit")
    values = body.model_dump()
    if kind is Category:
        repo.lock_category_tree(db)
    entity = require_item(db, kind, item_id, lock=True) if item_id else None
    if entity is not None and kind is Product and entity.status != "draft":
        raise IdentityError(409, "Return product to draft before editing")
    validate_links(db, kind, values, item_id)
    if entity is None:
        entity = kind(**values)
        repo.add(db, entity)
    else:
        for key, value in values.items():
            setattr(entity, key, value)
    try:
        repo.flush(db)
        audit(db, context, "catalogue_saved", actor.id, target=f"{kind.__tablename__}:{entity.id}")
        repo.commit(db)
    except IntegrityError:
        repo.rollback(db)
        raise IdentityError(409, "Catalogue entry conflicts with existing data") from None
    return entity


def remove(db, kind, item_id, context):
    actor = authorize(db, context, "catalogue.edit")
    entity = require_item(db, kind, item_id, lock=True)
    if kind is Product and entity.status != "draft":
        raise IdentityError(409, "Return product to draft before deleting")
    repo.delete(db, entity)
    audit(db, context, "catalogue_deleted", actor.id, target=f"{kind.__tablename__}:{item_id}")
    try:
        repo.commit(db)
    except IntegrityError:
        repo.rollback(db)
        raise IdentityError(409, "Entry is in use") from None
    return {"message": "Deleted"}


def transition(db, product_id, action, context):
    actor = authorize(db, context, "catalogue.publish" if action == "publish" else "catalogue.edit")
    product = require_item(db, Product, product_id, lock=True)
    if action == "submit" and product.status == "draft":
        product.status = "review"
    elif action == "draft" and product.status in ("review", "published"):
        # Withdrawing published material is a publishing decision too.
        if product.status == "published":
            authorize(db, context, "catalogue.publish")
        product.status = "draft"
    elif action == "publish" and product.status == "review":
        rights = repo.latest_rights(db, product.id)
        if not rights or rights.status != "licensed" or not repo.clean_file_exists(db, product.id):
            raise IdentityError(409, "A sanitized, clean file and valid licence are required")
        product.status = "published"
    else:
        raise IdentityError(409, "Invalid product transition")
    audit(db, context, f"product_{action}", actor.id, target=str(product.id))
    repo.commit(db)
    return product


def record_rights(db, product_id, body, context):
    actor = authorize(db, context, "catalogue.publish")
    product = require_item(db, Product, product_id, lock=True)
    previous = repo.latest_rights(db, product_id)
    rights = RightsRecord(
        product_id=product.id,
        status=body.status,
        evidence_reference=body.evidence_reference,
        recorded_by=actor.id,
        sequence=previous.sequence + 1 if previous else 1,
    )
    repo.add(db, rights)
    # Every change in rights evidence requires a new review and publication.
    if product.status == "published":
        product.status = "draft"
    audit(db, context, "product_rights_recorded", actor.id, target=str(product.id))
    repo.commit(db)
    return {"message": "Rights recorded"}


def create_file(db, product_id, object_key, sha256, size_bytes):
    """Reserve a quarantined file version inside the caller's transaction."""
    product = require_item(db, Product, product_id, lock=True)
    if product.status != "draft":
        raise IdentityError(409, "Return product to draft before uploading")
    item = ProductFile(
        product_id=product_id,
        version=repo.next_file_version(db, product_id),
        object_key=object_key,
        sha256=sha256,
        size_bytes=size_bytes,
        scan_status="pending",
        sanitized=False,
    )
    repo.add(db, item)
    repo.flush(db)
    return item


def get_file(db, file_id, lock=True):
    return require_item(db, ProductFile, file_id, lock=lock)


def set_file_scan_result(db, file_id, status, sanitized, sha256, size_bytes, object_key=None):
    if status not in ("clean", "infected", "failed") or (status != "clean" and sanitized):
        raise ValueError("Invalid scan result")
    initial = get_file(db, file_id, lock=False)
    product = require_item(db, Product, initial.product_id, lock=True)
    item = get_file(db, file_id)
    if object_key is not None:
        if status != "clean" or not sanitized:
            raise ValueError("Only sanitized clean files can replace the object key")
        item.object_key = object_key
    item.scan_status, item.sanitized = status, sanitized
    item.sha256, item.size_bytes = sha256, size_bytes
    if product.status == "published" and (status != "clean" or not sanitized):
        product.status = "draft"
    repo.flush(db)
    return item


def search_products(db, query, offset=0, limit=20):
    return repo.search_products(db, query, offset, limit)


def retry_failed_file(db, file_id):
    initial = get_file(db, file_id, lock=False)
    product = require_item(db, Product, initial.product_id, lock=True)
    item = get_file(db, file_id)
    if item.scan_status != "failed" or product.status != "draft":
        raise IdentityError(409, "File cannot be retried")
    item.scan_status = "pending"
    item.sanitized = False
    repo.flush(db)
    return item
