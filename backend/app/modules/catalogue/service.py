"""Catalogue business logic: taxonomy, products, images, file versions, rights and previews (plan §8.1)."""

from __future__ import annotations

import io
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import apply_sort
from app.core.schemas import PageParams
from app.core.security import sha256_hex
from app.core.text import plain_text, sanitize_html, unique_slug
from app.core.time import utcnow
from app.events.outbox import emit
from app.integrations.storage.provider import get_storage
from app.modules.audit import service as audit
from app.modules.catalogue.models import (
    Category,
    FileStatus,
    Preview,
    Product,
    ProductFile,
    ProductStatus,
    RightsRecord,
    RightsStatus,
    ScanStatus,
)
from app.modules.catalogue.repository import (
    CategoryRepository,
    EmployerRepository,
    InstitutionRepository,
    PreviewRepository,
    ProductFileRepository,
    ProductRepository,
    RightsRepository,
    SluggedRepository,
)
from app.modules.catalogue.schemas import (
    FileOut,
    PreviewOut,
    ProductAdminOut,
    ProductImageOut,
    ProductPublicOut,
    RefOut,
    ReviewQueueOut,
    RightsOut,
)

MIN_PUBLISHED_PRICE_KOBO = 5_000  # ₦50 — Paystack minimum charge
PDF_MAGIC = b"%PDF-"
MAX_PREVIEW_PAGES = 5
PRODUCT_SORTS = {"price_kobo": Product.price_kobo, "published_at": Product.published_at, "title": Product.title}

_SIMPLE_REPOS: dict[str, type[SluggedRepository]] = {"institution": InstitutionRepository, "employer": EmployerRepository}


# ------------------------------------------------------------------------------------------- taxonomy
def list_active_categories(db: Session) -> list[Category]:
    return CategoryRepository(db).active()


def list_all_categories(db: Session) -> list[Category]:
    return CategoryRepository(db).ordered(Category.sort_order, Category.name)


def list_simple(db: Session, kind: str, limit: int | None = None) -> list[Any]:
    repo = _SIMPLE_REPOS[kind](db)
    return repo.ordered(repo.model.name, limit=limit)


def create_category(db: Session, actor_id: uuid.UUID, data: dict[str, Any]) -> Category:
    repo = CategoryRepository(db)
    if data.get("parent_id") and repo.get(data["parent_id"]) is None:
        raise NotFound("Parent category not found.")
    data = {**data, "name": plain_text(data["name"]), "description": plain_text(data.get("description"))}
    cat = repo.add_and_flush(Category(**data, slug=unique_slug(data["name"], repo.slug_taken)))
    audit.record(db, action="catalogue.category_created", actor_id=actor_id, resource_type="category", resource_id=cat.id)
    db.commit()
    return cat


def update_category(db: Session, actor_id: uuid.UUID, cat_id: uuid.UUID, data: dict[str, Any]) -> Category:
    repo = CategoryRepository(db)
    cat = repo.get(cat_id)
    if cat is None:
        raise NotFound("Category not found.")
    if data.get("parent_id"):
        if repo.get(data["parent_id"]) is None:
            raise NotFound("Parent category not found.")
        if cat.id in repo.ancestor_ids(data["parent_id"]):  # covers self-parenting too
            raise BadRequest("Category hierarchy cycle detected.", code="CATEGORY_CYCLE")
    for k, v in data.items():
        setattr(cat, k, plain_text(v) if k in ("description", "name") else v)
    audit.record(db, action="catalogue.category_updated", actor_id=actor_id, resource_type="category", resource_id=cat.id,
                 details={"fields": sorted(data)})
    db.commit()
    return cat


def _clean_simple(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    if out.get("website") is not None:
        out["website"] = str(out["website"])
    for k in ("name", "short_name", "state", "sector", "description"):
        if k in out:
            out[k] = plain_text(out[k])
    return out


def create_simple(db: Session, actor_id: uuid.UUID, kind: str, data: dict[str, Any]) -> Any:
    repo = _SIMPLE_REPOS[kind](db)
    data = _clean_simple(data)
    obj = repo.add_and_flush(repo.model(**data, slug=unique_slug(data["name"], repo.slug_taken)))
    audit.record(db, action=f"catalogue.{kind}_created", actor_id=actor_id, resource_type=kind, resource_id=obj.id)
    db.commit()
    return obj


def update_simple(db: Session, actor_id: uuid.UUID, kind: str, obj_id: uuid.UUID, data: dict[str, Any]) -> Any:
    obj = _SIMPLE_REPOS[kind](db).get(obj_id)
    if obj is None:
        raise NotFound(f"{kind.title()} not found.")
    for k, v in _clean_simple(data).items():
        setattr(obj, k, v)
    audit.record(db, action=f"catalogue.{kind}_updated", actor_id=actor_id, resource_type=kind, resource_id=obj.id)
    db.commit()
    return obj


def category_descendants(db: Session, root_id: uuid.UUID) -> list[uuid.UUID]:
    return CategoryRepository(db).descendant_ids(root_id)


# ------------------------------------------------------------------------------------------- products: reads
def _ref(obj: Any) -> RefOut | None:
    return RefOut(id=obj.id, name=obj.name, slug=obj.slug) if obj is not None else None


def image_url(p: Product) -> str | None:
    return f"{settings.API_PREFIX}/products/{p.slug}/image" if p.image_object_key else None


def products_out(db: Session, products: Sequence[Product], admin: bool = False) -> list[Any]:
    """Serialise a page of products with a fixed number of queries (no per-row lookups)."""
    files = ProductFileRepository(db).get_many(p.current_file_id for p in products)
    cats = CategoryRepository(db).get_many(p.category_id for p in products)
    insts = InstitutionRepository(db).get_many(p.institution_id for p in products)
    emps = EmployerRepository(db).get_many(p.employer_id for p in products)
    previews = PreviewRepository(db).for_products((p.id for p in products), approved_only=not admin)
    rights = RightsRepository(db).latest_status_by_product(p.id for p in products) if admin else {}
    out = []
    for p in products:
        f = files.get(p.current_file_id) if p.current_file_id else None
        base = dict(
            id=p.id, title=p.title, slug=p.slug, summary=p.summary, description=p.description, exam_type=p.exam_type,
            exam_year=p.exam_year, price_kobo=p.price_kobo, currency=p.currency,
            page_count=f.page_count if f else None,
            category=_ref(cats.get(p.category_id)), institution=_ref(insts.get(p.institution_id)),
            employer=_ref(emps.get(p.employer_id)),
            previews=[PreviewOut(id=v.id, title=v.title, excerpt=v.excerpt, page_from=v.page_from, page_to=v.page_to,
                                 has_file=v.object_key is not None, status=v.status) for v in previews.get(p.id, [])],
            image_url=image_url(p), published_at=p.published_at,
        )
        out.append(ProductAdminOut(**base, status=p.status, current_file_id=p.current_file_id,
                                   download_limit=p.download_limit, rights_status=rights.get(p.id),
                                   created_at=p.created_at, updated_at=p.updated_at)
                   if admin else ProductPublicOut(**base))
    return out


def product_out(db: Session, p: Product, admin: bool = False) -> Any:
    return products_out(db, [p], admin)[0]


def list_public_products(db: Session, params: PageParams, *, q: str | None, category: str | None,
                         institution: str | None, employer: str | None, exam_type: str | None,
                         min_price: int | None, max_price: int | None, sort: str | None) -> dict[str, Any]:
    repo = ProductRepository(db)
    category_ids = None
    if category:
        cat = CategoryRepository(db).by_slug(category)
        if cat is None:
            return {"items": [], "page": params.page, "page_size": params.page_size, "total": 0}
        category_ids = category_descendants(db, cat.id)
    stmt = repo.public_stmt(category_ids=category_ids, institution=institution, employer=employer,
                            exam_type=exam_type, min_price=min_price, max_price=max_price)
    if q:
        tsq = func.websearch_to_tsquery("english", q)
        stmt = stmt.where(Product.search_vector.op("@@")(tsq))
        if sort in (None, "relevance"):
            stmt = stmt.order_by(func.ts_rank(Product.search_vector, tsq).desc(), Product.id)
    if not (q and sort in (None, "relevance")):
        stmt = apply_sort(stmt, None if sort == "relevance" else sort, PRODUCT_SORTS, Product.published_at.desc())
    return repo.page(stmt, params, lambda rows: products_out(db, rows))


def list_admin_products(db: Session, params: PageParams, *, status: str | None, q: str | None,
                        sort: str | None) -> dict[str, Any]:
    repo = ProductRepository(db)
    stmt = apply_sort(repo.admin_stmt(status=status, q=q), sort, {**PRODUCT_SORTS, "created_at": Product.created_at},
                      Product.created_at.desc())
    return repo.page(stmt, params, lambda rows: products_out(db, rows, admin=True))


def get_published_product(db: Session, slug: str) -> Product:
    p = ProductRepository(db).published_by_slug(slug)
    if p is None:
        raise NotFound("Product not found.")
    return p


def get_product(db: Session, product_id: uuid.UUID) -> Product:
    p = ProductRepository(db).get(product_id)
    if p is None:
        raise NotFound("Product not found.")
    return p


# ------------------------------------------------------------------------------------------- products: public API
# Used by commerce / fulfilment / ai so those modules never query catalogue tables themselves.
def is_sellable(p: Any) -> bool:
    return p is not None and p.status == ProductStatus.PUBLISHED and p.current_file_id is not None


def get_products(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Product]:
    return ProductRepository(db).get_many(ids)


def lock_products(db: Session, ids: Iterable[uuid.UUID]) -> list[Product]:
    return ProductRepository(db).lock_many(ids)


def product_search_selectable(tsq: Any) -> Any:
    return ProductRepository.search_selectable(tsq)


# ------------------------------------------------------------------------------------------- products: writes
def _validate_refs(db: Session, data: dict[str, Any]) -> None:
    for field, repo in (("category_id", CategoryRepository), ("institution_id", InstitutionRepository),
                        ("employer_id", EmployerRepository)):
        if data.get(field) and repo(db).get(data[field]) is None:
            raise NotFound(f"{field.replace('_id', '').title()} not found.", code="REFERENCE_NOT_FOUND")


def _clean_product(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    if "description" in out:
        out["description"] = sanitize_html(out["description"])
    for k in ("title", "summary", "exam_type"):
        if k in out:
            out[k] = plain_text(out[k])
    return out


def create_product(db: Session, actor_id: uuid.UUID, data: dict[str, Any]) -> Product:
    _validate_refs(db, data)
    data = _clean_product(data)
    repo = ProductRepository(db)
    p = repo.add_and_flush(Product(**data, slug=unique_slug(data["title"], repo.slug_taken), status=ProductStatus.DRAFT,
                                   currency=settings.CURRENCY, created_by=actor_id, updated_by=actor_id))
    audit.record(db, action="catalogue.product_created", actor_id=actor_id, resource_type="product", resource_id=p.id,
                 details={"price_kobo": p.price_kobo})
    db.commit()
    return p


def update_product(db: Session, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID,
                   data: dict[str, Any]) -> Product:
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED and "products.publish" not in perms:
        raise Forbidden("Only publishers can modify published products.", code="PUBLISHED_READ_ONLY")
    if p.status == ProductStatus.PUBLISHED and data.get("price_kobo") is not None \
            and data["price_kobo"] < MIN_PUBLISHED_PRICE_KOBO:
        raise ValidationFailed("Published products must cost at least ₦50.", code="PRICE_TOO_LOW")
    _validate_refs(db, data)
    old_price = p.price_kobo
    for k, v in _clean_product(data).items():
        setattr(p, k, v)
    p.updated_by = actor_id
    if "price_kobo" in data and data["price_kobo"] != old_price:
        audit.record(db, action="catalogue.price_changed", actor_id=actor_id, resource_type="product", resource_id=p.id,
                     details={"from_kobo": old_price, "to_kobo": data["price_kobo"]})
    audit.record(db, action="catalogue.product_updated", actor_id=actor_id, resource_type="product", resource_id=p.id,
                 details={"fields": sorted(data)})
    db.commit()
    return p


def approved_rights(db: Session, product_id: uuid.UUID) -> RightsRecord | None:
    return RightsRepository(db).approved(product_id, utcnow())


def publish_product(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED:
        return p
    problems = []
    f = ProductFileRepository(db).get(p.current_file_id) if p.current_file_id else None
    if f is None or f.status != FileStatus.PUBLISHED or f.scan_status != ScanStatus.CLEAN:
        problems.append("A scanned, sanitised and approved file version is required.")
    if approved_rights(db, p.id) is None:
        problems.append("Approved distribution rights are required.")
    if p.price_kobo < MIN_PUBLISHED_PRICE_KOBO:
        problems.append("Price must be at least ₦50.")
    if problems:
        raise Conflict("Product cannot be published yet.", code="PUBLICATION_BLOCKED", details=problems)
    p.status = ProductStatus.PUBLISHED
    p.published_at = p.published_at or utcnow()
    p.updated_by = actor_id
    emit(db, "product.published", {"product_id": p.id, "slug": p.slug})
    audit.record(db, action="catalogue.product_published", actor_id=actor_id, resource_type="product", resource_id=p.id)
    db.commit()
    return p


def archive_product(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    p = get_product(db, product_id)
    p.status = ProductStatus.ARCHIVED
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_archived", actor_id=actor_id, resource_type="product", resource_id=p.id)
    db.commit()
    return p


def restore_product(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    """ARCHIVED → DRAFT. Selling again requires the normal publication checks (file, rights, price)."""
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status != ProductStatus.ARCHIVED:
        raise Conflict("Only archived products can be restored.", code="NOT_ARCHIVED", details={"status": p.status})
    p.status = ProductStatus.DRAFT
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_restored", actor_id=actor_id, resource_type="product", resource_id=p.id)
    db.commit()
    return p


# ------------------------------------------------------------------------------------------- product image
# Only raster formats identified by their magic bytes are accepted. SVG (script-capable) and anything whose
# signature does not match is rejected; the stored type comes from the signature, never from the client.
_IMAGE_SIGNATURES: tuple[tuple[bytes, int, str, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "png"),
    (b"\xff\xd8\xff", 0, "image/jpeg", "jpg"),
    (b"WEBP", 8, "image/webp", "webp"),
)


def _sniff_image(data: bytes) -> tuple[str, str] | None:
    for magic, offset, ctype, ext in _IMAGE_SIGNATURES:
        if data[offset:offset + len(magic)] == magic and (ctype != "image/webp" or data[:4] == b"RIFF"):
            return ctype, ext
    return None


@dataclass(frozen=True)
class ImageContent:
    object_key: str
    content_type: str
    sha256: str | None


def upload_image(db: Session, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID,
                 data: bytes) -> ProductImageOut:
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED and "products.publish" not in perms:
        raise Forbidden("Only publishers can modify published products.", code="PUBLISHED_READ_ONLY")
    if not data:
        raise BadRequest("Empty file.", code="EMPTY_FILE")
    if len(data) > settings.MAX_IMAGE_BYTES:
        raise BadRequest("Image too large.", code="FILE_TOO_LARGE")
    sniffed = _sniff_image(data)
    if sniffed is None:
        raise BadRequest("Only PNG, JPEG or WebP images are accepted.", code="UNSUPPORTED_FILE_TYPE")
    ctype, ext = sniffed
    key = f"images/products/{p.id}/{uuid.uuid4()}.{ext}"  # new key per upload: no stale caches, old one kept for audit
    get_storage().put(key, data, ctype)
    p.image_object_key, p.image_content_type, p.image_sha256 = key, ctype, sha256_hex(data)
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_image_uploaded", actor_id=actor_id, resource_type="product",
                 resource_id=p.id, details={"sha256": p.image_sha256, "size": len(data), "content_type": ctype})
    db.commit()
    return ProductImageOut(product_id=p.id, image_url=image_url(p), content_type=ctype, sha256=p.image_sha256,
                           size=len(data))


def remove_image(db: Session, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID) -> Product:
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED and "products.publish" not in perms:
        raise Forbidden("Only publishers can modify published products.", code="PUBLISHED_READ_ONLY")
    p.image_object_key = p.image_content_type = p.image_sha256 = None
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_image_removed", actor_id=actor_id, resource_type="product",
                 resource_id=p.id)
    db.commit()
    return p


def public_image(db: Session, slug: str) -> ImageContent:
    p = ProductRepository(db).published_by_slug(slug)
    if p is None or not p.image_object_key:
        raise NotFound("Image not found.")
    return ImageContent(p.image_object_key, p.image_content_type, p.image_sha256)


# ------------------------------------------------------------------------------------------- files
def _looks_like_pdf(data: bytes) -> bool:
    return data.startswith(PDF_MAGIC) and b"%%EOF" in data[-2048:]


def list_files(db: Session, product_id: uuid.UUID) -> list[ProductFile]:
    return ProductFileRepository(db).for_product(product_id)


def get_file(db: Session, file_id: uuid.UUID) -> ProductFile:
    f = ProductFileRepository(db).get(file_id)
    if f is None:
        raise NotFound("File not found.")
    return f


def upload_file(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID, filename: str, content_type: str | None,
                data: bytes) -> ProductFile:
    """Upload pipeline steps 1–4 (size, type, signature, quarantine). Scanning etc. continue in workers."""
    p = ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if not data:
        raise BadRequest("Empty file.", code="EMPTY_FILE")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise BadRequest("File too large.", code="FILE_TOO_LARGE")
    safe_name = plain_text((filename or "upload.pdf").replace("\\", "/").split("/")[-1][:200]) or "upload.pdf"
    if not safe_name.lower().endswith(".pdf") or (content_type and content_type not in (
            "application/pdf", "application/x-pdf", "application/octet-stream")):
        raise BadRequest("Only PDF files are accepted.", code="UNSUPPORTED_FILE_TYPE")
    if not _looks_like_pdf(data):
        raise BadRequest("File content is not a valid PDF.", code="INVALID_PDF_SIGNATURE")
    files = ProductFileRepository(db)
    version = files.next_version(p.id)  # product row lock serialises concurrent uploads
    file_id = uuid.uuid4()
    key = f"quarantine/products/{p.id}/{file_id}.pdf"
    get_storage().put(key, data, "application/pdf")
    f = files.add_and_flush(ProductFile(
        id=file_id, product_id=p.id, version=version, original_filename=safe_name, object_key=key,
        sha256=sha256_hex(data), file_size=len(data), content_type="application/pdf",
        scan_status=ScanStatus.PENDING, status=FileStatus.QUARANTINED, uploaded_by=actor_id))
    emit(db, "file.uploaded", {"file_id": f.id, "product_id": p.id}, dedupe_key=f"file.uploaded:{f.id}")
    audit.record(db, action="catalogue.file_uploaded", actor_id=actor_id, resource_type="product_file", resource_id=f.id,
                 details={"sha256": f.sha256, "size": f.file_size, "version": version})
    db.commit()
    return f


def publish_file(db: Session, actor_id: uuid.UUID, file_id: uuid.UUID) -> ProductFile:
    files = ProductFileRepository(db)
    f = files.get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status == FileStatus.PUBLISHED:
        return f
    if f.status != FileStatus.READY or f.scan_status != ScanStatus.CLEAN or not f.clean_object_key:
        raise Conflict("File has not passed security validation.", code="FILE_NOT_READY",
                       details={"status": f.status, "scan_status": f.scan_status})
    if approved_rights(db, f.product_id) is None:
        raise Conflict("Distribution rights must be approved first.", code="RIGHTS_NOT_APPROVED")
    p = ProductRepository(db).get_for_update(f.product_id)
    if p.current_file_id and p.current_file_id != f.id:
        prev = files.get(p.current_file_id)
        if prev is not None:
            prev.status = FileStatus.SUPERSEDED
    f.status = FileStatus.PUBLISHED
    f.approved_by = actor_id
    f.published_at = utcnow()
    p.current_file_id = f.id
    audit.record(db, action="catalogue.file_published", actor_id=actor_id, resource_type="product_file", resource_id=f.id,
                 details={"product_id": str(p.id), "version": f.version})
    db.commit()
    return f


def reject_file(db: Session, actor_id: uuid.UUID, file_id: uuid.UUID, reason: str) -> ProductFile:
    """Reviewer rejects a clean file that is not fit to sell (wrong paper, poor scan, …). Published versions are
    replaced by uploading a new version instead, so buyers' entitlements never point at a rejected file."""
    f = ProductFileRepository(db).get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status != FileStatus.READY:
        raise Conflict("Only files awaiting publication can be rejected.", code="FILE_NOT_REJECTABLE",
                       details={"status": f.status})
    f.status = FileStatus.REJECTED
    f.scan_detail = f"rejected by reviewer: {plain_text(reason)}"[:500]
    audit.record(db, action="catalogue.file_rejected_by_reviewer", actor_id=actor_id, resource_type="product_file",
                 resource_id=f.id, details={"reason": plain_text(reason)})
    db.commit()
    return f


def rescan_file(db: Session, actor_id: uuid.UUID, file_id: uuid.UUID) -> ProductFile:
    """Re-queue a file whose processing failed for an operational reason (scanner/sanitiser error).
    Files found INFECTED are never re-queued: upload a new, clean copy instead."""
    f = ProductFileRepository(db).get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status != FileStatus.REJECTED or f.scan_status != ScanStatus.ERROR:
        raise Conflict("Only files that failed processing with an error can be rescanned.", code="FILE_NOT_RESCANNABLE",
                       details={"status": f.status, "scan_status": f.scan_status})
    f.status, f.scan_status, f.scan_detail, f.processed_at = FileStatus.QUARANTINED, ScanStatus.PENDING, None, None
    emit(db, "file.uploaded", {"file_id": f.id, "product_id": f.product_id}, dedupe_key=f"file.rescan:{uuid.uuid4()}")
    audit.record(db, action="catalogue.file_rescan_requested", actor_id=actor_id, resource_type="product_file",
                 resource_id=f.id)
    db.commit()
    return f


@dataclass(frozen=True)
class FileContent:
    object_key: str
    filename: str
    sha256: str | None


def review_file_content(db: Session, actor_id: uuid.UUID, file_id: uuid.UUID) -> FileContent:
    """Staff read access to the SANITISED copy, for content review. The quarantine original is never served,
    so an infected upload cannot reach a reviewer's machine. Every access is audited."""
    f = get_file(db, file_id)
    if f.scan_status != ScanStatus.CLEAN or not f.clean_object_key:
        raise Conflict("Only files that passed scanning and sanitisation can be opened.", code="FILE_NOT_CLEAN",
                       details={"status": f.status, "scan_status": f.scan_status})
    audit.record(db, action="catalogue.file_reviewed", actor_id=actor_id, resource_type="product_file", resource_id=f.id)
    db.commit()
    return FileContent(object_key=f.clean_object_key, filename=f"review-v{f.version}-{f.id}.pdf", sha256=f.clean_sha256)


def review_queue(db: Session) -> ReviewQueueOut:
    files = ProductFileRepository(db)
    failed = [f for f in files.by_status(FileStatus.REJECTED) if f.scan_status == ScanStatus.ERROR]
    return ReviewQueueOut(
        files_ready_to_publish=[FileOut.model_validate(f) for f in files.by_status(FileStatus.READY)],
        files_failed_processing=[FileOut.model_validate(f) for f in failed],
        rights_pending_review=[RightsOut.model_validate(r) for r in RightsRepository(db).pending()],
        previews_awaiting_approval=[preview_out(v) for v in PreviewRepository(db).drafts()])


def review_counts(db: Session) -> dict[str, int]:
    """Cheap counters for the admin dashboard."""
    by_status = ProductFileRepository(db).count_by_status()
    return {"files_ready_to_publish": int(by_status.get(FileStatus.READY, 0)),
            "files_quarantined": int(by_status.get(FileStatus.QUARANTINED, 0)),
            "rights_pending_review": len(RightsRepository(db).pending(limit=1000)),
            "previews_awaiting_approval": len(PreviewRepository(db).drafts(limit=1000))}


def lock_file(db: Session, file_id: uuid.UUID) -> ProductFile | None:
    return ProductFileRepository(db).get_for_update(file_id)


def get_files(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProductFile]:
    return ProductFileRepository(db).get_many(ids)


# ------------------------------------------------------------------------------------------- rights
def list_rights(db: Session, product_id: uuid.UUID) -> list[RightsRecord]:
    return RightsRepository(db).for_product(product_id)


def submit_rights(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID, data: dict[str, Any]) -> RightsRecord:
    get_product(db, product_id)
    data = {**data, "evidence_notes": plain_text(data.get("evidence_notes")),
            "rights_holder": plain_text(data["rights_holder"]), "evidence_reference": plain_text(data["evidence_reference"])}
    r = RightsRepository(db).add_and_flush(
        RightsRecord(product_id=product_id, submitted_by=actor_id, status=RightsStatus.PENDING, **data))
    audit.record(db, action="catalogue.rights_submitted", actor_id=actor_id, resource_type="rights_record", resource_id=r.id)
    db.commit()
    return r


def review_rights(db: Session, actor_id: uuid.UUID, rights_id: uuid.UUID, decision: str, note: str | None) -> RightsRecord:
    r = RightsRepository(db).get_for_update(rights_id)
    if r is None:
        raise NotFound("Rights record not found.")
    if r.submitted_by == actor_id and decision == RightsStatus.APPROVED:
        raise Forbidden("Rights evidence must be approved by a different person.", code="MAKER_CHECKER")
    if decision in (RightsStatus.APPROVED, RightsStatus.REJECTED) and r.status != RightsStatus.PENDING:
        raise Conflict("Rights record already reviewed.", code="ALREADY_REVIEWED")
    r.status = decision
    r.reviewed_by = actor_id
    r.reviewed_at = utcnow()
    r.review_note = plain_text(note)
    if decision == RightsStatus.REVOKED:
        db.flush()
        p = ProductRepository(db).get_for_update(r.product_id)
        if p.status == ProductStatus.PUBLISHED and approved_rights(db, p.id) is None:
            p.status = ProductStatus.ARCHIVED  # stop sales immediately when rights are withdrawn
    audit.record(db, action="catalogue.rights_reviewed", actor_id=actor_id, resource_type="rights_record", resource_id=r.id,
                 details={"decision": decision})
    db.commit()
    return r


# ------------------------------------------------------------------------------------------- previews
def preview_out(v: Preview) -> PreviewOut:
    return PreviewOut(id=v.id, title=v.title, excerpt=v.excerpt, page_from=v.page_from, page_to=v.page_to,
                      has_file=v.object_key is not None, status=v.status)


def create_preview(db: Session, actor_id: uuid.UUID, product_id: uuid.UUID, data: dict[str, Any]) -> Preview:
    p = get_product(db, product_id)
    pf, pt = data.get("page_from"), data.get("page_to")
    key = None
    if pf or pt:
        if not (pf and pt) or pt < pf or pt - pf + 1 > MAX_PREVIEW_PAGES:
            raise ValidationFailed(f"Preview page range must be 1–{MAX_PREVIEW_PAGES} pages.", code="INVALID_PAGE_RANGE")
        f = ProductFileRepository(db).get(p.current_file_id) if p.current_file_id else None
        if f is None or not f.clean_object_key or f.scan_status != ScanStatus.CLEAN:
            raise Conflict("A clean file version is required to build page previews.", code="FILE_NOT_READY")
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(io.BytesIO(get_storage().get(f.clean_object_key)))
        if pt > len(reader.pages):
            raise ValidationFailed("Page range exceeds document length.", code="INVALID_PAGE_RANGE")
        writer = PdfWriter()
        for i in range(pf - 1, pt):
            writer.add_page(reader.pages[i])
        buf = io.BytesIO()
        writer.write(buf)
        key = f"previews/{p.id}/{uuid.uuid4()}.pdf"
        get_storage().put(key, buf.getvalue(), "application/pdf")
    v = PreviewRepository(db).add_and_flush(
        Preview(product_id=p.id, title=plain_text(data["title"]), excerpt=plain_text(data.get("excerpt")),
                page_from=pf, page_to=pt, object_key=key, created_by=actor_id, status="DRAFT"))
    audit.record(db, action="catalogue.preview_created", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    db.commit()
    return v


def approve_preview(db: Session, actor_id: uuid.UUID, preview_id: uuid.UUID) -> Preview:
    v = PreviewRepository(db).get_for_update(preview_id)
    if v is None:
        raise NotFound("Preview not found.")
    v.status = "APPROVED"
    v.approved_by = actor_id
    audit.record(db, action="catalogue.preview_approved", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    db.commit()
    return v


def list_previews(db: Session, product_id: uuid.UUID) -> list[PreviewOut]:
    get_product(db, product_id)
    return [preview_out(v) for v in PreviewRepository(db).for_product(product_id)]


def withdraw_preview(db: Session, actor_id: uuid.UUID, preview_id: uuid.UUID) -> Preview:
    """APPROVED → DRAFT: takes a preview off the public product page immediately."""
    v = PreviewRepository(db).get_for_update(preview_id)
    if v is None:
        raise NotFound("Preview not found.")
    v.status = "DRAFT"
    v.approved_by = None
    audit.record(db, action="catalogue.preview_withdrawn", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    db.commit()
    return v


def public_preview_key(db: Session, slug: str, preview_id: uuid.UUID) -> str:
    p = ProductRepository(db).published_by_slug(slug)
    v = PreviewRepository(db).get(preview_id)
    if p is None or v is None or v.product_id != p.id or v.status != "APPROVED" or not v.object_key:
        raise NotFound("Preview not found.")
    return v.object_key



# ------------------------------------------------------------------------------------------- employers: public API
def employer_refs(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, RefOut]:
    return {k: _ref(v) for k, v in EmployerRepository(db).get_many(ids).items()}


def employer_exists(db: Session, employer_id: uuid.UUID) -> bool:
    return EmployerRepository(db).get(employer_id) is not None


def employer_id_by_slug(db: Session, slug: str) -> uuid.UUID | None:
    e = EmployerRepository(db).by_slug(slug)
    return e.id if e else None
