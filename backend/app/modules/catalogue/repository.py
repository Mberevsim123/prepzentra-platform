"""Catalogue data access."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, literal, or_, select
from sqlalchemy.orm import aliased

from app.core.repository import Repository
from app.core.text import HEADLINE_OPTIONS, contains_pattern
from app.modules.catalogue.models import (
    Category,
    Employer,
    Institution,
    Preview,
    Product,
    ProductFile,
    ProductStatus,
    RightsRecord,
    RightsStatus,
)


class SluggedRepository(Repository[Any]):
    async def slug_taken(self, slug: str) -> bool:
        return await self.db.scalar(select(self.model.id).where(self.model.slug == slug).limit(1)) is not None

    async def by_slug(self, slug: str) -> Any:
        return await self.db.scalar(select(self.model).where(self.model.slug == slug))

    async def ordered(self, *order: Any, limit: int | None = None) -> list[Any]:
        stmt = select(self.model).order_by(*order)
        return await self.all(stmt.limit(limit) if limit else stmt)


class CategoryRepository(SluggedRepository):
    model = Category

    async def active(self) -> list[Category]:
        return await self.all(select(Category).where(Category.status == "ACTIVE").order_by(Category.sort_order, Category.name))

    async def descendant_ids(self, root_id: uuid.UUID) -> list[uuid.UUID]:
        """Whole subtree in one recursive CTE (cycle-safe: UNION discards revisited rows)."""
        tree = select(Category.id).where(Category.id == root_id).cte("tree", recursive=True)
        child = aliased(Category)
        tree = tree.union(select(child.id).join(tree, child.parent_id == tree.c.id))
        return list(await self.db.scalars(select(tree.c.id)))

    async def ancestor_ids(self, start_id: uuid.UUID) -> list[uuid.UUID]:
        chain = select(Category.id, Category.parent_id).where(Category.id == start_id).cte("chain", recursive=True)
        parent = aliased(Category)
        chain = chain.union(select(parent.id, parent.parent_id).join(chain, parent.id == chain.c.parent_id))
        return list(await self.db.scalars(select(chain.c.id)))


class InstitutionRepository(SluggedRepository):
    model = Institution


class EmployerRepository(SluggedRepository):
    model = Employer


class ProductRepository(SluggedRepository):
    model = Product

    async def published_by_slug(self, slug: str) -> Product | None:
        return await self.db.scalar(select(Product).where(Product.slug == slug, Product.status == ProductStatus.PUBLISHED))

    async def lock_many(self, ids: Iterable[uuid.UUID]) -> list[Product]:
        """Deterministic lock order (by id) prevents deadlocks between concurrent checkouts."""
        return await self.all(select(Product).where(Product.id.in_(set(ids))).order_by(Product.id).with_for_update()
                              .execution_options(populate_existing=True))

    def public_stmt(self, *, category_ids: list[uuid.UUID] | None, institution: str | None, employer: str | None,
                    exam_type: str | None, min_price: int | None, max_price: int | None) -> Select:
        stmt = select(Product).where(Product.status == ProductStatus.PUBLISHED)
        if category_ids is not None:
            # Primary category, or any of the "Also listed in" categories
            stmt = stmt.where(or_(Product.category_id.in_(category_ids),
                                  Product.also_category_ids.overlap(list(category_ids))))
        if institution:
            stmt = stmt.join(Institution, Institution.id == Product.institution_id).where(Institution.slug == institution)
        if employer:
            stmt = stmt.join(Employer, Employer.id == Product.employer_id).where(Employer.slug == employer)
        if exam_type:
            stmt = stmt.where(func.lower(Product.exam_type) == exam_type.lower())
        if min_price is not None:
            stmt = stmt.where(Product.price_kobo >= min_price)
        if max_price is not None:
            stmt = stmt.where(Product.price_kobo <= max_price)
        return stmt

    def admin_stmt(self, *, status: str | None, q: str | None) -> Select:
        stmt = select(Product)
        if status:
            stmt = stmt.where(Product.status == status)
        if q:
            stmt = stmt.where(Product.title.ilike(contains_pattern(q), escape="\\"))
        return stmt

    @staticmethod
    def search_selectable(tsq: Any) -> Select:
        """Columns for the cross-module search union (owned here so search never touches Product directly)."""
        return (select(literal("product").label("type"), Product.id.label("id"), Product.slug, Product.title,
                       Product.summary, func.ts_rank(Product.search_vector, tsq).label("rank"),
                       func.ts_headline("english", func.coalesce(Product.summary, Product.title), tsq,
                                        HEADLINE_OPTIONS).label("snippet"),
                       Product.price_kobo.label("price_kobo"))
                .where(Product.status == ProductStatus.PUBLISHED, Product.search_vector.op("@@")(tsq)))


class ProductFileRepository(Repository[ProductFile]):
    model = ProductFile

    async def next_version(self, product_id: uuid.UUID) -> int:
        return (await self.db.scalar(select(func.max(ProductFile.version)).where(ProductFile.product_id == product_id)) or 0) + 1

    async def by_status(self, status: str, limit: int = 100) -> list[ProductFile]:
        return await self.all(select(ProductFile).where(ProductFile.status == status)
                        .order_by(ProductFile.created_at).limit(limit))

    async def count_by_status(self) -> dict[str, int]:
        return dict((await self.db.execute(select(ProductFile.status, func.count()).group_by(ProductFile.status))).all())

    async def for_product(self, product_id: uuid.UUID) -> list[ProductFile]:
        return await self.all(select(ProductFile).where(ProductFile.product_id == product_id)
                        .order_by(ProductFile.version.desc()))


class RightsRepository(Repository[RightsRecord]):
    model = RightsRecord

    async def approved(self, product_id: uuid.UUID, now: datetime) -> RightsRecord | None:
        return await self.db.scalar(
            select(RightsRecord)
            .where(RightsRecord.product_id == product_id, RightsRecord.status == RightsStatus.APPROVED,
                   or_(RightsRecord.valid_until.is_(None), RightsRecord.valid_until > now))
            .order_by(RightsRecord.reviewed_at.desc()).limit(1))

    async def pending(self, limit: int = 100) -> list[RightsRecord]:
        return await self.all(select(RightsRecord).where(RightsRecord.status == "PENDING")
                        .order_by(RightsRecord.created_at).limit(limit))

    async def for_product(self, product_id: uuid.UUID) -> list[RightsRecord]:
        return await self.all(select(RightsRecord).where(RightsRecord.product_id == product_id)
                        .order_by(RightsRecord.created_at.desc()))

    async def latest_status_by_product(self, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
        ids = set(product_ids)
        if not ids:
            return {}
        rows = (await self.db.execute(
            select(RightsRecord.product_id, RightsRecord.status)
            .where(RightsRecord.product_id.in_(ids))
            .distinct(RightsRecord.product_id)
            .order_by(RightsRecord.product_id, RightsRecord.created_at.desc()))).all()
        return {pid: status for pid, status in rows}


class PreviewRepository(Repository[Preview]):
    model = Preview

    async def for_products(self, product_ids: Iterable[uuid.UUID], *, approved_only: bool) -> dict[uuid.UUID, list[Preview]]:
        ids = set(product_ids)
        out: dict[uuid.UUID, list[Preview]] = defaultdict(list)
        if not ids:
            return out
        stmt = select(Preview).where(Preview.product_id.in_(ids))
        if approved_only:
            stmt = stmt.where(Preview.status == "APPROVED")
        for v in await self.db.scalars(stmt.order_by(Preview.created_at)):
            out[v.product_id].append(v)
        return out

    async def for_product(self, product_id: uuid.UUID) -> list[Preview]:
        return await self.all(select(Preview).where(Preview.product_id == product_id).order_by(Preview.created_at))

    async def drafts(self, limit: int = 100) -> list[Preview]:
        return await self.all(select(Preview).where(Preview.status == "DRAFT").order_by(Preview.created_at).limit(limit))
