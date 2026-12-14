"""Catalogue business logic: taxonomy, products, images, file versions, rights and previews (plan §8.1)."""

from __future__ import annotations

import asyncio
import io
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from anyio import to_thread
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deletion import refuse_if_used, usage
from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.pagination import apply_sort
from app.core.schemas import PageParams
from app.core.security import sha256_hex
from app.core.text import plain_text, sanitize_html, text_to_html, unique_slug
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
PRODUCT_SORTS = {"price_kobo": Product.price_kobo, "published_at": Product.published_at,
                 "updated_at": Product.updated_at, "title": Product.title}

_log = get_logger(__name__)
_SIMPLE_REPOS: dict[str, type[SluggedRepository]] = {"institution": InstitutionRepository, "employer": EmployerRepository}


# ------------------------------------------------------------------------------------------- taxonomy
async def list_active_categories(db: AsyncSession) -> list[Category]:
    return await CategoryRepository(db).active()


async def list_all_categories(db: AsyncSession) -> list[Category]:
    return await CategoryRepository(db).ordered(Category.sort_order, Category.name)


async def list_simple(db: AsyncSession, kind: str, limit: int | None = None) -> list[Any]:
    repo = _SIMPLE_REPOS[kind](db)
    return await repo.ordered(repo.model.name, limit=limit)


async def create_category(db: AsyncSession, actor_id: uuid.UUID, data: dict[str, Any]) -> Category:
    repo = CategoryRepository(db)
    if data.get("parent_id") and await repo.get(data["parent_id"]) is None:
        raise NotFound("Parent category not found.")
    data = {**data, "name": plain_text(data["name"]), "description": plain_text(data.get("description"))}
    cat = await repo.add_and_flush(Category(**data, slug=await unique_slug(data["name"], repo.slug_taken)))
    audit.record(db, action="catalogue.category_created", actor_id=actor_id, resource_type="category", resource_id=cat.id)
    await db.commit()
    return cat


async def update_category(db: AsyncSession, actor_id: uuid.UUID, cat_id: uuid.UUID, data: dict[str, Any]) -> Category:
    repo = CategoryRepository(db)
    cat = await repo.get(cat_id)
    if cat is None:
        raise NotFound("Category not found.")
    if data.get("parent_id"):
        if await repo.get(data["parent_id"]) is None:
            raise NotFound("Parent category not found.")
        if cat.id in await repo.ancestor_ids(data["parent_id"]):  # covers self-parenting too
            raise BadRequest("Category hierarchy cycle detected.", code="CATEGORY_CYCLE")
    for k, v in data.items():
        setattr(cat, k, plain_text(v) if k in ("description", "name") else v)
    audit.record(db, action="catalogue.category_updated", actor_id=actor_id, resource_type="category", resource_id=cat.id,
                 details={"fields": sorted(data)})
    await db.commit()
    return cat


def _clean_simple(data: dict[str, Any]) -> dict[str, Any]:
    out = dict(data)
    if out.get("website") is not None:
        out["website"] = str(out["website"])
    for k in ("name", "short_name", "state", "sector", "description"):
        if k in out:
            out[k] = plain_text(out[k])
    return out


async def create_simple(db: AsyncSession, actor_id: uuid.UUID, kind: str, data: dict[str, Any]) -> Any:
    repo = _SIMPLE_REPOS[kind](db)
    data = _clean_simple(data)
    obj = await repo.add_and_flush(repo.model(**data, slug=await unique_slug(data["name"], repo.slug_taken)))
    audit.record(db, action=f"catalogue.{kind}_created", actor_id=actor_id, resource_type=kind, resource_id=obj.id)
    await db.commit()
    return obj


async def update_simple(db: AsyncSession, actor_id: uuid.UUID, kind: str, obj_id: uuid.UUID, data: dict[str, Any]) -> Any:
    obj = await _SIMPLE_REPOS[kind](db).get(obj_id)
    if obj is None:
        raise NotFound(f"{kind.title()} not found.")
    for k, v in _clean_simple(data).items():
        setattr(obj, k, v)
    audit.record(db, action=f"catalogue.{kind}_updated", actor_id=actor_id, resource_type=kind, resource_id=obj.id)
    await db.commit()
    return obj


async def delete_category(db: AsyncSession, actor_id: uuid.UUID, cat_id: uuid.UUID) -> None:
    cat = await CategoryRepository(db).get(cat_id)
    if cat is None:
        raise NotFound("Category not found.")
    refuse_if_used("category", await usage(db, {
        "materials": ("SELECT count(*) FROM products WHERE category_id = :id", {"id": cat.id}),
        "subcategories": ("SELECT count(*) FROM categories WHERE parent_id = :id", {"id": cat.id}),
        # a category-scoped discount code would silently become site-wide if its category vanished
        "discount codes": ("SELECT count(*) FROM discounts WHERE category_id = :id", {"id": cat.id}),
    }), "Move those to another category first, or hide this one by setting it to inactive.")
    audit.record(db, action="catalogue.category_deleted", actor_id=actor_id, resource_type="category", resource_id=cat.id,
                 details={"name": cat.name, "slug": cat.slug})
    await db.delete(cat)
    await db.commit()


_SIMPLE_USES: dict[str, dict[str, str]] = {
    "institution": {"materials": "SELECT count(*) FROM products WHERE institution_id = :id"},
    "employer": {"materials": "SELECT count(*) FROM products WHERE employer_id = :id",
                 "job posts": "SELECT count(*) FROM jobs WHERE employer_id = :id"},
}


async def delete_simple(db: AsyncSession, actor_id: uuid.UUID, kind: str, obj_id: uuid.UUID) -> None:
    obj = await _SIMPLE_REPOS[kind](db).get(obj_id)
    label = "school" if kind == "institution" else kind
    if obj is None:
        raise NotFound(f"{label.title()} not found.")
    refuse_if_used(label, await usage(db, {k: (q, {"id": obj.id}) for k, q in _SIMPLE_USES[kind].items()}),
                   f"Link those to another {label} first.")
    audit.record(db, action=f"catalogue.{kind}_deleted", actor_id=actor_id, resource_type=kind, resource_id=obj.id,
                 details={"name": obj.name, "slug": obj.slug})
    await db.delete(obj)
    await db.commit()


async def category_descendants(db: AsyncSession, root_id: uuid.UUID) -> list[uuid.UUID]:
    return await CategoryRepository(db).descendant_ids(root_id)


# ------------------------------------------------------------------------------------------- products: reads
def _ref(obj: Any) -> RefOut | None:
    return RefOut(id=obj.id, name=obj.name, slug=obj.slug) if obj is not None else None


def image_url(p: Product) -> str | None:
    if not p.image_object_key:
        return None
    # The version (content hash) in the URL lets browsers and the CDN cache the image for a year: a new upload
    # gets a new hash, so a changed cover is never served stale.
    return f"{settings.API_PREFIX}/products/{p.slug}/image?v={(p.image_sha256 or '0')[:12]}"


async def products_out(db: AsyncSession, products: Sequence[Product], admin: bool = False) -> list[Any]:
    """Serialise a page of products with a fixed number of queries (no per-row lookups)."""
    files = await ProductFileRepository(db).get_many(p.current_file_id for p in products)
    cats = await CategoryRepository(db).get_many(
        [p.category_id for p in products] + [c for p in products for c in (p.also_category_ids or [])])
    insts = await InstitutionRepository(db).get_many(p.institution_id for p in products)
    emps = await EmployerRepository(db).get_many(p.employer_id for p in products)
    previews = await PreviewRepository(db).for_products((p.id for p in products), approved_only=not admin)
    rights = await RightsRepository(db).latest_status_by_product(p.id for p in products) if admin else {}
    out = []
    for p in products:
        f = files.get(p.current_file_id) if p.current_file_id else None
        base = dict(
            id=p.id, title=p.title, slug=p.slug, summary=p.summary, description=p.description, exam_type=p.exam_type,
            exam_year=p.exam_year, price_kobo=p.price_kobo, currency=p.currency,
            page_count=f.page_count if f else None, available=is_sellable(p), file_ready=f is not None,
            category=_ref(cats.get(p.category_id)), institution=_ref(insts.get(p.institution_id)),
            employer=_ref(emps.get(p.employer_id)),
            previews=[PreviewOut(id=v.id, title=v.title, excerpt=v.excerpt, page_from=v.page_from, page_to=v.page_to,
                                 has_file=v.object_key is not None, status=v.status) for v in previews.get(p.id, [])],
            image_url=image_url(p), published_at=p.published_at, updated_at=p.updated_at,
            product_type=p.product_type, highlights=list(p.highlights or []),
            exam_overview=dict(p.exam_overview or {}), faqs=list(p.faqs or []), tags=list(p.tags or []),
            also_categories=[r for r in (_ref(cats.get(c)) for c in (p.also_category_ids or [])) if r],
            job_level=p.job_level, requirements=p.requirements, seo_title=p.seo_title,
            meta_description=p.meta_description, focus_keyword=p.focus_keyword, canonical_url=p.canonical_url,
            noindex=p.noindex,
        )
        out.append(ProductAdminOut(**base, status=p.status, current_file_id=p.current_file_id,
                                   download_limit=p.download_limit, rights_status=rights.get(p.id),
                                   created_at=p.created_at)
                   if admin else ProductPublicOut(**base))
    return out


async def product_out(db: AsyncSession, p: Product, admin: bool = False) -> Any:
    return (await products_out(db, [p], admin))[0]


async def list_public_products(db: AsyncSession, params: PageParams, *, q: str | None, category: str | None,
                         institution: str | None, employer: str | None, exam_type: str | None,
                         min_price: int | None, max_price: int | None, sort: str | None) -> dict[str, Any]:
    repo = ProductRepository(db)
    category_ids = None
    if category:
        cat = await CategoryRepository(db).by_slug(category)
        if cat is None:
            return {"items": [], "page": params.page, "page_size": params.page_size, "total": 0}
        category_ids = await category_descendants(db, cat.id)
    stmt = repo.public_stmt(category_ids=category_ids, institution=institution, employer=employer,
                            exam_type=exam_type, min_price=min_price, max_price=max_price)
    if q:
        tsq = func.websearch_to_tsquery("english", q)
        stmt = stmt.where(Product.search_vector.op("@@")(tsq))
        if sort in (None, "relevance"):
            stmt = stmt.order_by(func.ts_rank(Product.search_vector, tsq).desc(), Product.id)
    if not (q and sort in (None, "relevance")):
        stmt = apply_sort(stmt, None if sort == "relevance" else sort, PRODUCT_SORTS, Product.published_at.desc()).order_by(Product.id)
    return await repo.page(stmt, params, lambda rows: products_out(db, rows))


async def list_admin_products(db: AsyncSession, params: PageParams, *, status: str | None, q: str | None,
                        sort: str | None) -> dict[str, Any]:
    repo = ProductRepository(db)
    stmt = apply_sort(repo.admin_stmt(status=status, q=q), sort, {**PRODUCT_SORTS, "created_at": Product.created_at},
                      Product.created_at.desc())
    return await repo.page(stmt, params, lambda rows: products_out(db, rows, admin=True))


async def get_published_product(db: AsyncSession, slug: str) -> Product:
    p = await ProductRepository(db).published_by_slug(slug)
    if p is None:
        raise NotFound("Product not found.")
    return p


async def get_product(db: AsyncSession, product_id: uuid.UUID) -> Product:
    p = await ProductRepository(db).get(product_id)
    if p is None:
        raise NotFound("Product not found.")
    return p


# ------------------------------------------------------------------------------------------- products: public API
# Used by commerce / fulfilment / ai so those modules never query catalogue tables themselves.
def is_sellable(p: Any) -> bool:
    return p is not None and p.status == ProductStatus.PUBLISHED


async def get_products(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Product]:
    return await ProductRepository(db).get_many(ids)


async def lock_products(db: AsyncSession, ids: Iterable[uuid.UUID]) -> list[Product]:
    return await ProductRepository(db).lock_many(ids)


def product_search_selectable(tsq: Any) -> Any:
    return ProductRepository.search_selectable(tsq)


# ------------------------------------------------------------------------------------------- products: writes
async def _validate_refs(db: AsyncSession, data: dict[str, Any]) -> None:
    for field, repo in (("category_id", CategoryRepository), ("institution_id", InstitutionRepository),
                        ("employer_id", EmployerRepository)):
        if data.get(field) and await repo(db).get(data[field]) is None:
            raise NotFound(f"{field.replace('_id', '').title()} not found.", code="REFERENCE_NOT_FOUND")
    extra = data.get("also_category_ids") or []
    if extra:
        found = await CategoryRepository(db).get_many(extra)
        if len(found) != len(set(extra)):
            raise NotFound("One of the extra categories was not found.", code="REFERENCE_NOT_FOUND")


# Columns that are NOT NULL: a None in the request means "leave as it is", never "clear".
_NOT_NULL_CONTENT = ("slug", "product_type", "highlights", "exam_overview", "faqs", "tags", "also_category_ids",
                     "noindex")
_PLAIN_FIELDS = ("title", "summary", "exam_type", "job_level", "requirements", "seo_title", "meta_description",
                 "focus_keyword")


def _plain_list(items: list[str] | None, *, lower: bool = False) -> list[str]:
    seen: dict[str, str] = {}
    for raw in items or []:
        v = (plain_text(raw) or "").strip()
        if lower:
            v = v.lower()
        if v and v.lower() not in seen:
            seen[v.lower()] = v
    return list(seen.values())


def _clean_product(data: dict[str, Any], primary_category: uuid.UUID | None = None) -> dict[str, Any]:
    out = {k: v for k, v in data.items() if not (k in _NOT_NULL_CONTENT and v is None)}
    if "description" in out:
        out["description"] = sanitize_html(text_to_html(out["description"]))  # plain text or HTML
    for k in _PLAIN_FIELDS:
        if k in out and out[k] is not None:
            out[k] = plain_text(out[k]) or None
    if "highlights" in out:
        out["highlights"] = _plain_list(out["highlights"])
    if "tags" in out:
        out["tags"] = _plain_list(out["tags"], lower=True)
    if "faqs" in out:
        out["faqs"] = [{"question": plain_text(f["question"]), "answer": plain_text(f["answer"])}
                       for f in out["faqs"] if plain_text(f["question"]) and plain_text(f["answer"])]
    if "exam_overview" in out:
        ov = out["exam_overview"]
        out["exam_overview"] = {
            "intro": plain_text(ov.get("intro")) or None,
            "stats": [{"label": plain_text(s["label"]), "value": plain_text(s["value"])} for s in ov.get("stats", [])
                      if plain_text(s["label"]) and plain_text(s["value"])],
            "question_types": _plain_list(ov.get("question_types")),
        }
    if "also_category_ids" in out:
        primary = out.get("category_id", primary_category)
        out["also_category_ids"] = list(dict.fromkeys(c for c in out["also_category_ids"] if c != primary))
    return out


async def _claim_slug(repo: ProductRepository, slug: str, current: str | None = None) -> str:
    if slug != current and await repo.slug_taken(slug):
        raise Conflict("Another material already uses this URL slug. Choose a different one.", code="SLUG_TAKEN")
    return slug


async def create_product(db: AsyncSession, actor_id: uuid.UUID, data: dict[str, Any]) -> Product:
    await _validate_refs(db, data)
    data = _clean_product(data)
    repo = ProductRepository(db)
    slug = data.pop("slug", None)
    slug = await _claim_slug(repo, slug) if slug else await unique_slug(data["title"], repo.slug_taken)
    p = await repo.add_and_flush(Product(**data, slug=slug, status=ProductStatus.DRAFT,
                                   currency=settings.CURRENCY, created_by=actor_id, updated_by=actor_id))
    audit.record(db, action="catalogue.product_created", actor_id=actor_id, resource_type="product", resource_id=p.id,
                 details={"price_kobo": p.price_kobo})
    await db.commit()
    return p


async def update_product(db: AsyncSession, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID,
                   data: dict[str, Any]) -> Product:
    p = await ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED and "products.publish" not in perms:
        raise Forbidden("Only publishers can modify published products.", code="PUBLISHED_READ_ONLY")
    if p.status == ProductStatus.PUBLISHED and data.get("price_kobo") is not None \
            and data["price_kobo"] < MIN_PUBLISHED_PRICE_KOBO:
        raise ValidationFailed("Published products must cost at least ₦50.", code="PRICE_TOO_LOW")
    await _validate_refs(db, data)
    old_price = p.price_kobo
    cleaned = _clean_product(data, primary_category=p.category_id)
    if "slug" in cleaned:
        cleaned["slug"] = await _claim_slug(ProductRepository(db), cleaned["slug"], current=p.slug)
    for k, v in cleaned.items():
        setattr(p, k, v)
    p.updated_by = actor_id
    if "price_kobo" in data and data["price_kobo"] != old_price:
        audit.record(db, action="catalogue.price_changed", actor_id=actor_id, resource_type="product", resource_id=p.id,
                     details={"from_kobo": old_price, "to_kobo": data["price_kobo"]})
    audit.record(db, action="catalogue.product_updated", actor_id=actor_id, resource_type="product", resource_id=p.id,
                 details={"fields": sorted(data)})
    await db.commit()
    return p


async def approved_rights(db: AsyncSession, product_id: uuid.UUID) -> RightsRecord | None:
    return await RightsRepository(db).approved(product_id, utcnow())


SELF_CERTIFIED_REFERENCE = "Published directly by the super administrator"


async def _self_certify_rights(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID) -> None:
    """Super-admin direct publish: record the owner's own sign-off as approved rights, so the audit trail and the
    "approved rights" invariant (downloads, revocation) stay exactly as they are for the reviewed path."""
    if await approved_rights(db, product_id) is not None:
        return
    now = utcnow()
    r = await RightsRepository(db).add_and_flush(RightsRecord(
        product_id=product_id, rights_holder="PrepZentra", licence_type="OWNED",
        evidence_reference=SELF_CERTIFIED_REFERENCE, status=RightsStatus.APPROVED,
        submitted_by=actor_id, reviewed_by=actor_id, reviewed_at=now,
        review_note="Self-certified by the super administrator at publication."))
    audit.record(db, action="catalogue.rights_self_certified", actor_id=actor_id, resource_type="rights_record",
                 resource_id=r.id, details={"product_id": str(product_id)})


async def _activate_file(db: AsyncSession, actor_id: uuid.UUID, p: Product, f: ProductFile) -> None:
    """Make a clean file the version buyers download (superseding the previous one)."""
    files = ProductFileRepository(db)
    if p.current_file_id and p.current_file_id != f.id:
        prev = await files.get(p.current_file_id)
        if prev is not None:
            prev.status = FileStatus.SUPERSEDED
    f.status = FileStatus.PUBLISHED
    f.approved_by = actor_id
    f.published_at = utcnow()
    p.current_file_id = f.id
    await db.flush()
    # Resolve already-paid orders in the same transaction as publication.
    from app.modules.fulfilment.service import attach_published_file

    await attach_published_file(db, p.id, f.id)
    audit.record(db, action="catalogue.file_published", actor_id=actor_id, resource_type="product_file", resource_id=f.id,
                 details={"product_id": str(p.id), "version": f.version})


async def _direct_publish_prepare(db: AsyncSession, actor_id: uuid.UUID, p: Product) -> None:
    """One-step publish for the super admin: self-certify rights and, if a clean upload is waiting, take it live.

    A PDF is not required to publish; orders may be placed while it is being prepared. An upload that is still
    being scanned is switched on automatically when it passes
    (`activate_owner_upload`). The malware scan and sanitiser are never skipped."""
    await _self_certify_rights(db, actor_id, p.id)
    newest = next(iter(await ProductFileRepository(db).for_product(p.id)), None)
    if newest is not None and newest.status == FileStatus.READY and newest.scan_status == ScanStatus.CLEAN:
        await _activate_file(db, actor_id, p, newest)
    await db.flush()


async def activate_owner_upload(db: AsyncSession, f: ProductFile) -> None:
    """After a clean scan: if the material is already live with no PDF yet and the super admin uploaded this one,
    make it the file buyers get. Every other upload still waits for a publisher (maker-checker)."""
    if not settings.SUPER_ADMIN_DIRECT_PUBLISH or f.uploaded_by is None:
        return
    p = await ProductRepository(db).get_for_update(f.product_id)
    if p is None or p.status != ProductStatus.PUBLISHED or p.current_file_id is not None:
        return
    from app.modules.identity.models import Role, UserRole  # local: identity imports catalogue indirectly
    from app.modules.identity.permissions import SUPER_ADMIN

    is_owner = await db.scalar(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                               .where(UserRole.user_id == f.uploaded_by, Role.name == SUPER_ADMIN))
    if is_owner is not None:
        await _activate_file(db, f.uploaded_by, p, f)


async def publish_product(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID, *, direct: bool = False) -> Product:
    p = await ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED:
        return p
    if direct:
        await _direct_publish_prepare(db, actor_id, p)
    # A page can be published and ordered before its PDF is ready.
    problems = []
    if await approved_rights(db, p.id) is None:
        problems.append("Approved distribution rights are required.")
    if p.price_kobo < MIN_PUBLISHED_PRICE_KOBO:
        problems.append("Price must be at least ₦50.")
    if problems:
        raise Conflict("Product cannot be published yet.", code="PUBLICATION_BLOCKED", details=problems)
    p.status = ProductStatus.PUBLISHED
    p.published_at = p.published_at or utcnow()
    p.updated_by = actor_id
    await emit(db, "product.published", {"product_id": p.id, "slug": p.slug})
    audit.record(db, action="catalogue.product_published", actor_id=actor_id, resource_type="product", resource_id=p.id)
    await db.commit()
    return p


async def archive_product(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    p = await get_product(db, product_id)
    p.status = ProductStatus.ARCHIVED
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_archived", actor_id=actor_id, resource_type="product", resource_id=p.id)
    await db.commit()
    return p


async def delete_product(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID) -> None:
    """Delete a material that was never sold, with its files, previews and rights records.

    Anything ever ordered stays forever (order lines, receipts and customers' downloads point at it): archive it instead.
    """
    p = await ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    refuse_if_used("material", await usage(db, {
        "orders": ("SELECT count(DISTINCT order_id) FROM order_items WHERE product_id = :id", {"id": p.id}),
        "customer downloads": ("SELECT count(*) FROM entitlements WHERE product_id = :id", {"id": p.id}),
    }), "Materials that have been ordered are kept for customers' receipts and downloads. Archive it instead to take it off the site.")
    files = list(await db.scalars(select(ProductFile).where(ProductFile.product_id == p.id)))
    previews = list(await db.scalars(select(Preview).where(Preview.product_id == p.id)))
    keys = [k for f in files for k in (f.object_key, f.clean_object_key) if k]
    keys += [pv.object_key for pv in previews if pv.object_key]
    keys += [f"{pv.object_key}.p{n}.webp" for pv in previews if pv.object_key for n in range(1, preview_page_total(pv) + 1)]
    if p.image_object_key:
        keys.append(p.image_object_key)
        keys += [f"{p.image_object_key}.w{w}.webp" for w in IMAGE_WIDTHS]  # resized copies served to the site
    # files and product point at each other; unlink first (a published row must have a file, so step it out of PUBLISHED)
    status = p.status
    p.status, p.current_file_id = ProductStatus.ARCHIVED, None
    await db.flush()
    await db.execute(delete(RightsRecord).where(RightsRecord.product_id == p.id))
    await db.execute(delete(Preview).where(Preview.product_id == p.id))
    await db.execute(delete(ProductFile).where(ProductFile.product_id == p.id))
    audit.record(db, action="catalogue.product_deleted", actor_id=actor_id, resource_type="product", resource_id=p.id,
                 details={"title": p.title, "slug": p.slug, "status": status, "files": len(files)})
    await db.delete(p)  # cart lines go with it (ON DELETE CASCADE)
    await db.commit()
    storage = get_storage()
    for key in keys:  # after commit: a leftover object is harmless, a missing one for a live row is not
        try:
            await storage.delete(key)
        except Exception:  # noqa: BLE001
            _log.warning("product_object_delete_failed", product_id=str(product_id))


async def restore_product(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID) -> Product:
    """ARCHIVED → DRAFT. Selling again requires the normal publication checks (file, rights, price)."""
    p = await ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status != ProductStatus.ARCHIVED:
        raise Conflict("Only archived products can be restored.", code="NOT_ARCHIVED", details={"status": p.status})
    p.status = ProductStatus.DRAFT
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_restored", actor_id=actor_id, resource_type="product", resource_id=p.id)
    await db.commit()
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


async def upload_image(db: AsyncSession, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID,
                 data: bytes) -> ProductImageOut:
    p = await ProductRepository(db).get_for_update(product_id)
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
    await get_storage().put(key, data, ctype)
    p.image_object_key, p.image_content_type, p.image_sha256 = key, ctype, sha256_hex(data)
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_image_uploaded", actor_id=actor_id, resource_type="product",
                 resource_id=p.id, details={"sha256": p.image_sha256, "size": len(data), "content_type": ctype})
    await db.commit()
    return ProductImageOut(product_id=p.id, image_url=image_url(p), content_type=ctype, sha256=p.image_sha256,
                           size=len(data))


async def remove_image(db: AsyncSession, actor_id: uuid.UUID, perms: frozenset[str], product_id: uuid.UUID) -> Product:
    p = await ProductRepository(db).get_for_update(product_id)
    if p is None:
        raise NotFound("Product not found.")
    if p.status == ProductStatus.PUBLISHED and "products.publish" not in perms:
        raise Forbidden("Only publishers can modify published products.", code="PUBLISHED_READ_ONLY")
    p.image_object_key = p.image_content_type = p.image_sha256 = None
    p.updated_by = actor_id
    audit.record(db, action="catalogue.product_image_removed", actor_id=actor_id, resource_type="product",
                 resource_id=p.id)
    await db.commit()
    return p


async def public_image(db: AsyncSession, slug: str, width: int | None = None) -> ImageContent:
    p = await ProductRepository(db).published_by_slug(slug)
    if p is None or not p.image_object_key:
        raise NotFound("Image not found.")
    original = ImageContent(p.image_object_key, p.image_content_type, p.image_sha256)
    if width is None:
        return original
    return await image_variant(original, width)


# Cover sizes the site asks for: a small, fast WebP per display size instead of the multi-megabyte original.
# A fixed list (never an arbitrary number) so nobody can make the server generate unlimited variants.
IMAGE_WIDTHS = (240, 480, 960)


def _render_variant(data: bytes, width: int) -> bytes:
    import io

    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 40_000_000  # originals are capped at 2 MB; refuse decompression bombs regardless
    with Image.open(io.BytesIO(data)) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        if im.width > width:
            im = im.resize((width, max(1, round(im.height * width / im.width))), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, "WEBP", quality=80, method=4)
        return out.getvalue()


async def image_variant(original: ImageContent, width: int) -> ImageContent:
    """A resized WebP copy of a stored image, generated once and kept next to the original in storage."""
    import asyncio

    if width not in IMAGE_WIDTHS:
        raise BadRequest("Unsupported image width.", code="INVALID_WIDTH")
    storage = get_storage()
    key = f"{original.object_key}.w{width}.webp"
    tag = f"{original.sha256 or 'x'}-w{width}"
    if not await storage.exists(key):
        data = await storage.get(original.object_key)
        try:
            variant = await asyncio.to_thread(_render_variant, data, width)
        except Exception:  # noqa: BLE001 - an unreadable image falls back to the original
            return original
        await storage.put(key, variant, "image/webp")
    return ImageContent(key, "image/webp", tag)


# ------------------------------------------------------------------------------------------- files
def _looks_like_pdf(data: bytes) -> bool:
    return data.startswith(PDF_MAGIC) and b"%%EOF" in data[-2048:]


async def list_files(db: AsyncSession, product_id: uuid.UUID) -> list[ProductFile]:
    return await ProductFileRepository(db).for_product(product_id)


async def get_file(db: AsyncSession, file_id: uuid.UUID) -> ProductFile:
    f = await ProductFileRepository(db).get(file_id)
    if f is None:
        raise NotFound("File not found.")
    return f


async def upload_file(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID, filename: str, content_type: str | None,
                data: bytes) -> ProductFile:
    """Upload pipeline steps 1–4 (size, type, signature, quarantine). Scanning etc. continue in workers."""
    p = await ProductRepository(db).get_for_update(product_id)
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
    digest = await to_thread.run_sync(sha256_hex, data)  # hashing a large upload must not stall the event loop
    files = ProductFileRepository(db)
    version = await files.next_version(p.id)  # product row lock serialises concurrent uploads
    file_id = uuid.uuid4()
    key = f"quarantine/products/{p.id}/{file_id}.pdf"
    await get_storage().put(key, data, "application/pdf")
    f = await files.add_and_flush(ProductFile(
        id=file_id, product_id=p.id, version=version, original_filename=safe_name, object_key=key,
        sha256=digest, file_size=len(data), content_type="application/pdf",
        scan_status=ScanStatus.PENDING, status=FileStatus.QUARANTINED, uploaded_by=actor_id))
    await emit(db, "file.uploaded", {"file_id": f.id, "product_id": p.id}, dedupe_key=f"file.uploaded:{f.id}")
    audit.record(db, action="catalogue.file_uploaded", actor_id=actor_id, resource_type="product_file", resource_id=f.id,
                 details={"sha256": f.sha256, "size": f.file_size, "version": version})
    await db.commit()
    if settings.FILE_SCAN_INLINE_SECONDS > 0:
        await _process_upload_inline(db, f.id, data)
        await db.refresh(f)
    return f


async def _process_upload_inline(db: AsyncSession, file_id: uuid.UUID, data: bytes) -> None:
    """Steps 5–7 right away, with the bytes already in memory, so an admin sees READY within seconds instead of
    waiting for the worker. Bounded by FILE_SCAN_INLINE_SECONDS: anything slower or transiently failing is left
    QUARANTINED, and the already-committed `file.uploaded` event lets the worker finish it (it skips files that are
    no longer QUARANTINED, so the two paths never process a file twice)."""
    from app.modules.catalogue.handlers import (
        scan_and_clean,  # import here: handlers imports this module's models
    )

    budget = settings.FILE_SCAN_INLINE_SECONDS

    async def run() -> None:
        stmt = (select(ProductFile).where(ProductFile.id == file_id).with_for_update(skip_locked=True)
                .execution_options(populate_existing=True))
        f = await db.scalar(stmt)
        if f is None or f.status != FileStatus.QUARANTINED:
            return  # the worker already has it (row locked) or finished it
        await scan_and_clean(db, f, data, timeout=budget, defer_on_timeout=True)
        await db.commit()

    started = asyncio.get_running_loop().time()
    try:
        await asyncio.wait_for(run(), timeout=budget + 2)
        _log.info("file_processed_inline", file_id=str(file_id),
                 seconds=round(asyncio.get_running_loop().time() - started, 2))
    except Exception as exc:  # noqa: BLE001 - deferring to the worker is always safe
        await db.rollback()
        _log.info("file_scan_deferred_to_worker", file_id=str(file_id), reason=type(exc).__name__)


async def publish_file(db: AsyncSession, actor_id: uuid.UUID, file_id: uuid.UUID, *, direct: bool = False) -> ProductFile:
    files = ProductFileRepository(db)
    f = await files.get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status == FileStatus.PUBLISHED:
        return f
    if f.status != FileStatus.READY or f.scan_status != ScanStatus.CLEAN or not f.clean_object_key:
        raise Conflict("File has not passed security validation.", code="FILE_NOT_READY",
                       details={"status": f.status, "scan_status": f.scan_status})
    if direct:
        await _self_certify_rights(db, actor_id, f.product_id)
        await db.flush()
    if await approved_rights(db, f.product_id) is None:
        raise Conflict("Distribution rights must be approved first.", code="RIGHTS_NOT_APPROVED")
    p = await ProductRepository(db).get_for_update(f.product_id)
    await _activate_file(db, actor_id, p, f)
    await db.commit()
    return f


async def reject_file(db: AsyncSession, actor_id: uuid.UUID, file_id: uuid.UUID, reason: str) -> ProductFile:
    """Reviewer rejects a clean file that is not fit to sell (wrong paper, poor scan, …). Published versions are
    replaced by uploading a new version instead, so buyers' entitlements never point at a rejected file."""
    f = await ProductFileRepository(db).get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status != FileStatus.READY:
        raise Conflict("Only files awaiting publication can be rejected.", code="FILE_NOT_REJECTABLE",
                       details={"status": f.status})
    f.status = FileStatus.REJECTED
    f.scan_detail = f"rejected by reviewer: {plain_text(reason)}"[:500]
    audit.record(db, action="catalogue.file_rejected_by_reviewer", actor_id=actor_id, resource_type="product_file",
                 resource_id=f.id, details={"reason": plain_text(reason)})
    await db.commit()
    return f


async def rescan_file(db: AsyncSession, actor_id: uuid.UUID, file_id: uuid.UUID) -> ProductFile:
    """Re-queue a file whose processing failed for an operational reason (scanner/sanitiser error).
    Files found INFECTED are never re-queued: upload a new, clean copy instead."""
    f = await ProductFileRepository(db).get_for_update(file_id)
    if f is None:
        raise NotFound("File not found.")
    if f.status != FileStatus.REJECTED or f.scan_status != ScanStatus.ERROR:
        raise Conflict("Only files that failed processing with an error can be rescanned.", code="FILE_NOT_RESCANNABLE",
                       details={"status": f.status, "scan_status": f.scan_status})
    f.status, f.scan_status, f.scan_detail, f.processed_at = FileStatus.QUARANTINED, ScanStatus.PENDING, None, None
    await emit(db, "file.uploaded", {"file_id": f.id, "product_id": f.product_id}, dedupe_key=f"file.rescan:{uuid.uuid4()}")
    audit.record(db, action="catalogue.file_rescan_requested", actor_id=actor_id, resource_type="product_file",
                 resource_id=f.id)
    await db.commit()
    return f


@dataclass(frozen=True)
class FileContent:
    object_key: str
    filename: str
    sha256: str | None


async def review_file_content(db: AsyncSession, actor_id: uuid.UUID, file_id: uuid.UUID) -> FileContent:
    """Staff read access to the SANITISED copy, for content review. The quarantine original is never served,
    so an infected upload cannot reach a reviewer's machine. Every access is audited."""
    f = await get_file(db, file_id)
    if f.scan_status != ScanStatus.CLEAN or not f.clean_object_key:
        raise Conflict("Only files that passed scanning and sanitisation can be opened.", code="FILE_NOT_CLEAN",
                       details={"status": f.status, "scan_status": f.scan_status})
    audit.record(db, action="catalogue.file_reviewed", actor_id=actor_id, resource_type="product_file", resource_id=f.id)
    await db.commit()
    return FileContent(object_key=f.clean_object_key, filename=f"review-v{f.version}-{f.id}.pdf", sha256=f.clean_sha256)


async def review_queue(db: AsyncSession) -> ReviewQueueOut:
    files = ProductFileRepository(db)
    failed = [f for f in await files.by_status(FileStatus.REJECTED) if f.scan_status == ScanStatus.ERROR]
    return ReviewQueueOut(
        files_ready_to_publish=[FileOut.model_validate(f) for f in await files.by_status(FileStatus.READY)],
        files_failed_processing=[FileOut.model_validate(f) for f in failed],
        rights_pending_review=[RightsOut.model_validate(r) for r in await RightsRepository(db).pending()],
        previews_awaiting_approval=[preview_out(v) for v in await PreviewRepository(db).drafts()])


async def review_counts(db: AsyncSession) -> dict[str, int]:
    """Cheap counters for the admin dashboard."""
    by_status = await ProductFileRepository(db).count_by_status()
    return {"files_ready_to_publish": int(by_status.get(FileStatus.READY, 0)),
            "files_quarantined": int(by_status.get(FileStatus.QUARANTINED, 0)),
            "rights_pending_review": len(await RightsRepository(db).pending(limit=1000)),
            "previews_awaiting_approval": len(await PreviewRepository(db).drafts(limit=1000))}


async def lock_file(db: AsyncSession, file_id: uuid.UUID) -> ProductFile | None:
    return await ProductFileRepository(db).get_for_update(file_id)


async def get_files(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, ProductFile]:
    return await ProductFileRepository(db).get_many(ids)


# ------------------------------------------------------------------------------------------- rights
async def list_rights(db: AsyncSession, product_id: uuid.UUID) -> list[RightsRecord]:
    return await RightsRepository(db).for_product(product_id)


async def submit_rights(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID, data: dict[str, Any]) -> RightsRecord:
    await get_product(db, product_id)
    data = {**data, "evidence_notes": plain_text(data.get("evidence_notes")),
            "rights_holder": plain_text(data["rights_holder"]), "evidence_reference": plain_text(data["evidence_reference"])}
    r = await RightsRepository(db).add_and_flush(
        RightsRecord(product_id=product_id, submitted_by=actor_id, status=RightsStatus.PENDING, **data))
    audit.record(db, action="catalogue.rights_submitted", actor_id=actor_id, resource_type="rights_record", resource_id=r.id)
    await db.commit()
    return r


async def review_rights(db: AsyncSession, actor_id: uuid.UUID, rights_id: uuid.UUID, decision: str, note: str | None,
                        *, direct: bool = False) -> RightsRecord:
    r = await RightsRepository(db).get_for_update(rights_id)
    if r is None:
        raise NotFound("Rights record not found.")
    if r.submitted_by == actor_id and decision == RightsStatus.APPROVED and not direct:
        raise Forbidden("Rights evidence must be approved by a different person.", code="MAKER_CHECKER")
    if decision in (RightsStatus.APPROVED, RightsStatus.REJECTED) and r.status != RightsStatus.PENDING:
        raise Conflict("Rights record already reviewed.", code="ALREADY_REVIEWED")
    r.status = decision
    r.reviewed_by = actor_id
    r.reviewed_at = utcnow()
    r.review_note = plain_text(note)
    if decision == RightsStatus.REVOKED:
        await db.flush()
        p = await ProductRepository(db).get_for_update(r.product_id)
        if p.status == ProductStatus.PUBLISHED and await approved_rights(db, p.id) is None:
            p.status = ProductStatus.ARCHIVED  # stop sales immediately when rights are withdrawn
    audit.record(db, action="catalogue.rights_reviewed", actor_id=actor_id, resource_type="rights_record", resource_id=r.id,
                 details={"decision": decision})
    await db.commit()
    return r


# ------------------------------------------------------------------------------------------- previews
def preview_out(v: Preview) -> PreviewOut:
    return PreviewOut(id=v.id, title=v.title, excerpt=v.excerpt, page_from=v.page_from, page_to=v.page_to,
                      has_file=v.object_key is not None, status=v.status)


def _extract_pages(data: bytes, page_from: int, page_to: int) -> bytes | None:
    """Copy pages [page_from, page_to] (1-based) of an already sanitised PDF; None if out of range. Synchronous:
    runs in a worker thread."""
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(io.BytesIO(data))
    if page_to > len(reader.pages):
        return None
    writer = PdfWriter()
    for i in range(page_from - 1, page_to):
        writer.add_page(reader.pages[i])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def create_preview(db: AsyncSession, actor_id: uuid.UUID, product_id: uuid.UUID, data: dict[str, Any]) -> Preview:
    p = await get_product(db, product_id)
    pf, pt = data.get("page_from"), data.get("page_to")
    key = None
    if pf or pt:
        if not (pf and pt) or pt < pf or pt - pf + 1 > MAX_PREVIEW_PAGES:
            raise ValidationFailed(f"Preview page range must be 1–{MAX_PREVIEW_PAGES} pages.", code="INVALID_PAGE_RANGE")
        f = await ProductFileRepository(db).get(p.current_file_id) if p.current_file_id else None
        if f is None or not f.clean_object_key or f.scan_status != ScanStatus.CLEAN:
            raise Conflict("A clean file version is required to build page previews.", code="FILE_NOT_READY")
        source = await get_storage().get(f.clean_object_key)
        excerpt = await to_thread.run_sync(_extract_pages, source, pf, pt)  # PDF parsing is CPU-bound
        if excerpt is None:
            raise ValidationFailed("Page range exceeds document length.", code="INVALID_PAGE_RANGE")
        key = f"previews/{p.id}/{uuid.uuid4()}.pdf"
        await get_storage().put(key, excerpt, "application/pdf")
    v = await PreviewRepository(db).add_and_flush(
        Preview(product_id=p.id, title=plain_text(data["title"]), excerpt=plain_text(data.get("excerpt")),
                page_from=pf, page_to=pt, object_key=key, created_by=actor_id, status="DRAFT"))
    audit.record(db, action="catalogue.preview_created", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    await db.commit()
    return v


async def approve_preview(db: AsyncSession, actor_id: uuid.UUID, preview_id: uuid.UUID) -> Preview:
    v = await PreviewRepository(db).get_for_update(preview_id)
    if v is None:
        raise NotFound("Preview not found.")
    v.status = "APPROVED"
    v.approved_by = actor_id
    audit.record(db, action="catalogue.preview_approved", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    await db.commit()
    return v


async def list_previews(db: AsyncSession, product_id: uuid.UUID) -> list[PreviewOut]:
    await get_product(db, product_id)
    return [preview_out(v) for v in await PreviewRepository(db).for_product(product_id)]


async def withdraw_preview(db: AsyncSession, actor_id: uuid.UUID, preview_id: uuid.UUID) -> Preview:
    """APPROVED → DRAFT: takes a preview off the public product page immediately."""
    v = await PreviewRepository(db).get_for_update(preview_id)
    if v is None:
        raise NotFound("Preview not found.")
    v.status = "DRAFT"
    v.approved_by = None
    audit.record(db, action="catalogue.preview_withdrawn", actor_id=actor_id, resource_type="preview", resource_id=v.id)
    await db.commit()
    return v


def _pdf_page_count(data: bytes) -> int:
    from pypdf import PdfReader

    return len(PdfReader(io.BytesIO(data)).pages)


def auto_preview_pages(total: int) -> int:
    """How many opening pages the automatic free preview shows: enough to judge the style, never the content."""
    return 3 if total >= 10 else 2 if total >= 4 else 1


async def ensure_auto_previews(db: AsyncSession, limit: int = 20) -> int:
    """Give every live material with a clean PDF and no preview an approved preview of its opening pages.

    Runs on a short schedule, so a preview appears within moments of a PDF going live, and existing materials are
    backfilled. Admins can still add, withdraw or replace previews; a material that has any preview is left alone.
    """
    has_preview = select(Preview.id).where(Preview.product_id == Product.id).exists()
    rows = list(await db.scalars(
        select(Product).where(Product.status == ProductStatus.PUBLISHED, Product.current_file_id.is_not(None), ~has_preview)
        .limit(limit)))
    made = 0
    for p in rows:
        f = await ProductFileRepository(db).get(p.current_file_id)
        if f is None or not f.clean_object_key or f.scan_status != ScanStatus.CLEAN:
            continue
        try:
            source = await get_storage().get(f.clean_object_key)
            total = f.page_count or await to_thread.run_sync(_pdf_page_count, source)
            last = auto_preview_pages(total)
            excerpt = await to_thread.run_sync(_extract_pages, source, 1, last)
        except Exception:  # noqa: BLE001 - one unreadable file must not stop the others
            _log.warning("auto_preview_failed", product_id=str(p.id))
            continue
        if excerpt is None:
            continue
        key = f"previews/{p.id}/{uuid.uuid4()}.pdf"
        await get_storage().put(key, excerpt, "application/pdf")
        v = await PreviewRepository(db).add_and_flush(Preview(
            product_id=p.id, title="Free sample pages", page_from=1, page_to=last, object_key=key, status="APPROVED",
            excerpt=f"The first {'page' if last == 1 else f'{last} pages'} of this pack, so you can check the question "
                    "style and explanations before you buy."))
        audit.record(db, action="catalogue.preview_auto_created", actor_id=None, resource_type="preview", resource_id=v.id,
                     details={"product_id": str(p.id), "pages": last})
        made += 1
    if made:
        await db.commit()
    return made


async def public_preview(db: AsyncSession, slug: str, preview_id: uuid.UUID) -> Preview:
    p = await ProductRepository(db).published_by_slug(slug)
    v = await PreviewRepository(db).get(preview_id)
    if p is None or v is None or v.product_id != p.id or v.status != "APPROVED" or not v.object_key:
        raise NotFound("Preview not found.")
    return v


def preview_page_total(v: Preview) -> int:
    return (v.page_to - v.page_from + 1) if v.page_from and v.page_to else 1


async def preview_page_image(db: AsyncSession, slug: str, preview_id: uuid.UUID, page: int) -> ImageContent:
    """Page `page` (1-based) of a public preview as a watermarked WebP image, rendered once and stored.

    Previews are shown as images, never sent as a PDF, so visitors can read the sample pages but not download them.
    """
    from app.integrations.pdf.tools import render_preview_page
    from app.workers.isolation import run_isolated

    v = await public_preview(db, slug, preview_id)
    if not 1 <= page <= preview_page_total(v):
        raise NotFound("Preview page not found.")
    storage = get_storage()
    key = f"{v.object_key}.p{page}.webp"
    if not await storage.exists(key):
        source = await storage.get(v.object_key)
        image = await run_isolated(render_preview_page, source, page - 1, 1000, timeout=30)
        await storage.put(key, image, "image/webp")
    return ImageContent(key, "image/webp", f"{v.id}-p{page}")


async def admin_preview_key(db: AsyncSession, preview_id: uuid.UUID) -> str:
    v = await PreviewRepository(db).get(preview_id)
    if v is None or not v.object_key:
        raise NotFound("Preview not found.")
    return v.object_key



# ------------------------------------------------------------------------------------------- employers: public API
async def employer_refs(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, RefOut]:
    return {k: _ref(v) for k, v in (await EmployerRepository(db).get_many(ids)).items()}


async def employer_exists(db: AsyncSession, employer_id: uuid.UUID) -> bool:
    return await EmployerRepository(db).get(employer_id) is not None


async def employer_id_by_slug(db: AsyncSession, slug: str) -> uuid.UUID | None:
    e = await EmployerRepository(db).by_slug(slug)
    return e.id if e else None


async def public_stats(db: AsyncSession) -> dict[str, int]:
    """Live counts for the homepage, straight from the database (never estimated or inflated)."""
    from sqlalchemy import text

    row = (await db.execute(text("""
        SELECT
          (SELECT count(*) FROM products WHERE status = 'PUBLISHED') AS materials,
          (SELECT count(DISTINCT u.id) FROM users u JOIN user_roles ur ON ur.user_id = u.id
             JOIN roles r ON r.id = ur.role_id
            WHERE r.name = 'customer' AND u.status IN ('ACTIVE', 'PENDING_VERIFICATION')
              AND NOT EXISTS (SELECT 1 FROM user_roles x JOIN roles y ON y.id = x.role_id
                              WHERE x.user_id = u.id AND y.name <> 'customer')) AS learners,
          (SELECT count(DISTINCT s.user_id) FROM sessions s
            WHERE s.revoked_at IS NULL AND s.expires_at > now() AND s.last_seen_at > now() - interval '15 minutes') AS studying_now,
          (SELECT coalesce(sum(used_count), 0) FROM entitlements) AS downloads
    """))).mappings().one()
    return {k: int(v or 0) for k, v in row.items()}


# ------------------------------------------------------------------------------------------- media library
MEDIA_KINDS = ("cover", "pdf", "preview")


async def media_library(db: AsyncSession, params: PageParams, *, kind: str | None, q: str | None) -> dict[str, Any]:
    """Every stored media item in one list, newest first: cover images, every uploaded PDF version and every
    free-preview excerpt, each tied to its material. Read-only: media is managed on the material itself."""
    products = {p.id: p for p in (await db.scalars(select(Product))).all()}
    items: list[dict[str, Any]] = []
    for p in products.values():
        if p.image_object_key:
            items.append(dict(
                id=f"cover:{p.id}", kind="cover", name=f"{p.slug}-cover", content_type=p.image_content_type,
                status=p.status, product=p, created_at=p.updated_at or p.created_at,
                url=f"{settings.API_PREFIX}/admin/products/{p.id}/image"))
    for f in (await db.scalars(select(ProductFile))).all():
        p = products.get(f.product_id)
        if p is not None:
            items.append(dict(
                id=f"pdf:{f.id}", kind="pdf", name=f"{f.original_filename} (v{f.version})", content_type=f.content_type,
                size_bytes=f.file_size, page_count=f.page_count, status=f.status, product=p, created_at=f.created_at,
                url=f"{settings.API_PREFIX}/admin/files/{f.id}/content" if f.clean_object_key else None))
    for v in (await db.scalars(select(Preview))).all():
        p = products.get(v.product_id)
        if p is not None:
            pages = f" (pages {v.page_from}–{v.page_to})" if v.page_from and v.page_to else ""
            items.append(dict(
                id=f"preview:{v.id}", kind="preview", name=f"{v.title}{pages}",
                content_type="application/pdf" if v.object_key else "text/plain", status=v.status, product=p,
                created_at=v.created_at,
                url=f"{settings.API_PREFIX}/admin/previews/{v.id}/file" if v.object_key else None))
    summary = {f"{k}s": sum(1 for i in items if i["kind"] == k) for k in MEDIA_KINDS}
    if kind:
        items = [i for i in items if i["kind"] == kind]
    if q:
        needle = q.strip().lower()
        items = [i for i in items if needle in i["name"].lower() or needle in i["product"].title.lower()]
    items.sort(key=lambda i: i["created_at"], reverse=True)
    page = items[params.offset: params.offset + params.page_size]
    for i in page:
        p = i.pop("product")
        i.update(product_id=p.id, product_title=p.title, product_status=p.status)
    return {"items": page, "page": params.page, "page_size": params.page_size, "total": len(items), "summary": summary}


async def admin_image(db: AsyncSession, product_id: uuid.UUID) -> ImageContent:
    """A material's cover for staff, whatever its status (drafts included)."""
    p = await ProductRepository(db).get(product_id)
    if p is None or not p.image_object_key:
        raise NotFound("Image not found.")
    return ImageContent(p.image_object_key, p.image_content_type, p.image_sha256)
