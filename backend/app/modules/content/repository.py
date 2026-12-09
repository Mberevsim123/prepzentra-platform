"""Recruitment posts, pages and revisions — data access."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, literal, or_, select, update

from app.core.repository import Repository
from app.core.text import HEADLINE_OPTIONS, contains_pattern
from app.modules.content.models import ContentRevision, ContentStatus, Job, JobCategory, Page


def public_job_filter(now: datetime, include_expired: bool = False) -> ColumnElement[bool]:
    live = or_(Job.status == ContentStatus.PUBLISHED, and_(Job.status == ContentStatus.SCHEDULED, Job.publish_at <= now))
    if include_expired:
        return or_(live, Job.status == ContentStatus.EXPIRED)
    return and_(live, or_(Job.application_deadline.is_(None), Job.application_deadline > now))


class JobRepository(Repository[Job]):
    model = Job

    async def slug_taken(self, slug: str) -> bool:
        return await self.exists(slug=slug)

    async def public_by_slug(self, slug: str, now: datetime) -> Job | None:
        return await self.db.scalar(select(Job).where(Job.slug == slug, public_job_filter(now, include_expired=True)))

    def public_stmt(self, now: datetime, *, include_expired: bool, employer_ids: list[uuid.UUID] | None,
                    category: str | None, state: str | None, employment_type: str | None) -> Select:
        stmt = select(Job).where(public_job_filter(now, include_expired))
        if employer_ids is not None:
            stmt = stmt.where(Job.employer_id.in_(employer_ids))
        if category:
            stmt = stmt.join(JobCategory, JobCategory.id == Job.job_category_id).where(JobCategory.slug == category)
        if state:
            stmt = stmt.where(func.lower(Job.state) == state.lower())
        if employment_type:
            stmt = stmt.where(Job.employment_type == employment_type)
        return stmt

    def admin_stmt(self, *, status: str | None, q: str | None) -> Select:
        stmt = select(Job)
        if status:
            stmt = stmt.where(Job.status == status)
        if q:
            stmt = stmt.where(Job.title.ilike(contains_pattern(q), escape="\\"))
        return stmt.order_by(Job.created_at.desc())

    async def due_scheduled_for_update(self, now: datetime) -> list[Job]:
        return await self.all(select(Job).where(Job.status == ContentStatus.SCHEDULED, Job.publish_at <= now)
                        .with_for_update(skip_locked=True))

    async def expire_past_deadline(self, now: datetime) -> int:
        return (await self.db.execute(update(Job).where(Job.status == ContentStatus.PUBLISHED,
                                                 Job.application_deadline.is_not(None),
                                                 Job.application_deadline <= now)
                               .values(status=ContentStatus.EXPIRED))).rowcount or 0

    @staticmethod
    def search_selectable(tsq: Any, now: datetime) -> Select:
        return (select(literal("job").label("type"), Job.id.label("id"), Job.slug, Job.title, Job.summary,
                       func.ts_rank(Job.search_vector, tsq).label("rank"),
                       func.ts_headline("english", func.coalesce(Job.summary, Job.title), tsq,
                                        HEADLINE_OPTIONS).label("snippet"),
                       literal(None).label("price_kobo"))
                .where(public_job_filter(now), Job.search_vector.op("@@")(tsq)))


class JobCategoryRepository(Repository[JobCategory]):
    model = JobCategory

    async def slug_taken(self, slug: str) -> bool:
        return await self.exists(slug=slug)

    async def ordered(self) -> list[JobCategory]:
        return await self.all(select(JobCategory).order_by(JobCategory.name))


class PageRepository(Repository[Page]):
    model = Page

    async def slug_taken(self, slug: str) -> bool:
        return await self.exists(slug=slug)

    async def published_by_slug(self, slug: str) -> Page | None:
        return await self.db.scalar(select(Page).where(Page.slug == slug, Page.status == ContentStatus.PUBLISHED))

    async def ordered(self) -> list[Page]:
        return await self.all(select(Page).order_by(Page.updated_at.desc()))


class RevisionRepository(Repository[ContentRevision]):
    model = ContentRevision

    async def next_number(self, entity_type: str, entity_id: uuid.UUID) -> int:
        return (await self.db.scalar(select(func.max(ContentRevision.revision)).where(
            ContentRevision.entity_type == entity_type, ContentRevision.entity_id == entity_id)) or 0) + 1

    async def history(self, entity_type: str, entity_id: uuid.UUID) -> list[ContentRevision]:
        return await self.all(select(ContentRevision).where(ContentRevision.entity_type == entity_type,
                                                      ContentRevision.entity_id == entity_id)
                        .order_by(ContentRevision.revision.desc()))
