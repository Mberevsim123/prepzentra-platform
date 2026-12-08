"""Recruitment posts and pages: drafts, scheduling, expiry and revision history (plan §8.2)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound
from app.core.schemas import PageParams
from app.core.text import plain_text, sanitize_html, unique_slug
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.audit import service as audit
from app.modules.catalogue import service as catalogue
from app.modules.catalogue.schemas import RefOut
from app.modules.content.models import ContentRevision, ContentStatus, Job, JobCategory, Page
from app.modules.content.repository import (
    JobCategoryRepository,
    JobRepository,
    PageRepository,
    RevisionRepository,
)
from app.modules.content.schemas import JobAdminOut, JobPublicOut

_JOB_FIELDS = ["title", "employer_id", "job_category_id", "summary", "description", "location", "state",
               "employment_type", "eligibility", "application_deadline", "application_instructions",
               "external_application_url", "status", "publish_at"]
_PAGE_FIELDS = ["slug", "title", "body", "status"]


def _snapshot(obj: Any, fields: list[str]) -> dict[str, Any]:
    out = {}
    for f in fields:
        v = getattr(obj, f)
        out[f] = str(v) if isinstance(v, uuid.UUID) else (v.isoformat() if hasattr(v, "isoformat") else v)
    return out


def _revise(db: Session, entity_type: str, obj: Any, fields: list[str], actor_id: uuid.UUID, note: str | None) -> None:
    repo = RevisionRepository(db)
    repo.add(ContentRevision(entity_type=entity_type, entity_id=obj.id, revision=repo.next_number(entity_type, obj.id),
                             snapshot=_snapshot(obj, fields), change_note=plain_text(note), changed_by=actor_id))


def _clean_job_data(data: dict[str, Any]) -> dict[str, Any]:
    data = dict(data)
    data.pop("change_note", None)
    if data.get("external_application_url") is not None:
        data["external_application_url"] = str(data["external_application_url"])
    for f in ("description", "eligibility", "application_instructions"):
        if f in data:
            data[f] = sanitize_html(data[f])
    for f in ("title", "summary", "location", "state"):  # titles feed HTML search snippets: never store markup
        if f in data:
            data[f] = plain_text(data[f])
    return data


def _check_refs(db: Session, data: dict[str, Any]) -> None:
    if data.get("employer_id") and not catalogue.employer_exists(db, data["employer_id"]):
        raise NotFound("Employer not found.", code="REFERENCE_NOT_FOUND")
    if data.get("job_category_id") and JobCategoryRepository(db).get(data["job_category_id"]) is None:
        raise NotFound("Job category not found.", code="REFERENCE_NOT_FOUND")


# ---------------------------------------------------------------------------- jobs: reads
def jobs_out(db: Session, jobs: Sequence[Job], admin: bool = False) -> list[Any]:
    """Batch serialisation: two lookups per page instead of two per job."""
    emps = catalogue.employer_refs(db, (j.employer_id for j in jobs))
    cats = JobCategoryRepository(db).get_many(j.job_category_id for j in jobs)
    now = utcnow()
    out = []
    for job in jobs:
        cat = cats.get(job.job_category_id) if job.job_category_id else None
        base = dict(
            id=job.id, title=job.title, slug=job.slug, summary=job.summary, description=job.description,
            location=job.location, state=job.state, employment_type=job.employment_type, eligibility=job.eligibility,
            application_deadline=job.application_deadline, application_instructions=job.application_instructions,
            external_application_url=job.external_application_url,
            employer=emps.get(job.employer_id) if job.employer_id else None,
            category=RefOut(id=cat.id, name=cat.name, slug=cat.slug) if cat else None,
            published_at=job.published_at or (job.publish_at if job.status == ContentStatus.SCHEDULED else None),
            is_expired=job.status == ContentStatus.EXPIRED or bool(job.application_deadline
                                                                   and job.application_deadline <= now),
        )
        out.append(JobAdminOut(**base, status=job.status, publish_at=job.publish_at, created_at=job.created_at,
                               updated_at=job.updated_at) if admin else JobPublicOut(**base))
    return out


def job_out(db: Session, job: Job, admin: bool = False) -> Any:
    return jobs_out(db, [job], admin)[0]


def list_public_jobs(db: Session, params: PageParams, *, q: str | None, employer: str | None, category: str | None,
                     state: str | None, employment_type: str | None, include_expired: bool,
                     sort: str | None) -> dict[str, Any]:
    from sqlalchemy import func

    from app.core.pagination import apply_sort

    repo = JobRepository(db)
    employer_ids = None
    if employer:
        eid = catalogue.employer_id_by_slug(db, employer)
        employer_ids = [eid] if eid else []
    stmt = repo.public_stmt(utcnow(), include_expired=include_expired, employer_ids=employer_ids, category=category,
                            state=state, employment_type=employment_type)
    if q:
        tsq = func.websearch_to_tsquery("english", q)
        stmt = stmt.where(Job.search_vector.op("@@")(tsq))
        if sort is None:
            stmt = stmt.order_by(func.ts_rank(Job.search_vector, tsq).desc(), Job.id)
    if not (q and sort is None):
        sorts = {"published_at": Job.published_at, "application_deadline": Job.application_deadline, "title": Job.title}
        stmt = apply_sort(stmt, sort, sorts, Job.published_at.desc().nullslast())
    return repo.page(stmt, params, lambda rows: jobs_out(db, rows))


def get_public_job(db: Session, slug: str) -> Job:
    job = JobRepository(db).public_by_slug(slug, utcnow())
    if job is None:
        raise NotFound("Job not found.")
    return job


def list_admin_jobs(db: Session, params: PageParams, *, status: str | None, q: str | None) -> dict[str, Any]:
    repo = JobRepository(db)
    return repo.page(repo.admin_stmt(status=status, q=q), params, lambda rows: jobs_out(db, rows, admin=True))


def get_job(db: Session, job_id: uuid.UUID) -> Job:
    job = JobRepository(db).get(job_id)
    if job is None:
        raise NotFound("Job not found.")
    return job


def job_search_selectable(tsq: Any) -> Any:
    return JobRepository.search_selectable(tsq, utcnow())


def revisions(db: Session, entity_type: str, entity_id: uuid.UUID) -> list[ContentRevision]:
    return RevisionRepository(db).history(entity_type, entity_id)


# ---------------------------------------------------------------------------- jobs: writes
def create_job(db: Session, actor_id: uuid.UUID, data: dict[str, Any]) -> Job:
    note = data.get("change_note")
    data = _clean_job_data(data)
    _check_refs(db, data)
    repo = JobRepository(db)
    job = repo.add_and_flush(Job(**data, slug=unique_slug(data["title"], repo.slug_taken), status=ContentStatus.DRAFT,
                                 created_by=actor_id, updated_by=actor_id))
    _revise(db, "job", job, _JOB_FIELDS, actor_id, note or "created")
    audit.record(db, action="content.job_created", actor_id=actor_id, resource_type="job", resource_id=job.id)
    db.commit()
    return job


def update_job(db: Session, actor_id: uuid.UUID, perms: frozenset[str], job_id: uuid.UUID, data: dict[str, Any]) -> Job:
    job = JobRepository(db).get_for_update(job_id)
    if job is None:
        raise NotFound("Job not found.")
    if job.status in (ContentStatus.PUBLISHED, ContentStatus.SCHEDULED) and "jobs.publish" not in perms:
        raise Forbidden("Only publishers can edit published or scheduled posts.", code="PUBLISHED_READ_ONLY")
    note = data.get("change_note")
    data = _clean_job_data(data)
    _check_refs(db, data)
    for k, v in data.items():
        setattr(job, k, v)
    job.updated_by = actor_id
    if job.status == ContentStatus.EXPIRED and job.application_deadline and job.application_deadline > utcnow():
        job.status = ContentStatus.PUBLISHED  # deadline extended
    _revise(db, "job", job, _JOB_FIELDS, actor_id, note)
    audit.record(db, action="content.job_updated", actor_id=actor_id, resource_type="job", resource_id=job.id,
                 details={"fields": sorted(data)})
    db.commit()
    return job


def publish_job(db: Session, actor_id: uuid.UUID, job_id: uuid.UUID, publish_at: Any = None) -> Job:
    job = JobRepository(db).get_for_update(job_id)
    if job is None:
        raise NotFound("Job not found.")
    if job.status == ContentStatus.ARCHIVED:
        raise Conflict("Archived posts cannot be published.", code="INVALID_STATE")
    if not job.external_application_url and not job.application_instructions:
        raise Conflict("Application instructions or an application URL are required.", code="PUBLICATION_BLOCKED")
    now = utcnow()
    if job.application_deadline and job.application_deadline <= now:
        raise Conflict("Application deadline has already passed.", code="DEADLINE_PASSED")
    if publish_at is not None and publish_at > now:
        job.status = ContentStatus.SCHEDULED
        job.publish_at = publish_at
    else:
        job.status = ContentStatus.PUBLISHED
        job.publish_at = now
        job.published_at = now
        emit(db, "job.published", {"job_id": job.id, "slug": job.slug}, dedupe_key=f"job.published:{job.id}")
    job.updated_by = actor_id
    _revise(db, "job", job, _JOB_FIELDS, actor_id, "scheduled" if job.status == ContentStatus.SCHEDULED else "published")
    audit.record(db, action="content.job_published", actor_id=actor_id, resource_type="job", resource_id=job.id,
                 details={"status": job.status, "publish_at": job.publish_at.isoformat() if job.publish_at else None})
    db.commit()
    return job


def archive_job(db: Session, actor_id: uuid.UUID, job_id: uuid.UUID) -> Job:
    job = JobRepository(db).get_for_update(job_id)
    if job is None:
        raise NotFound("Job not found.")
    job.status = ContentStatus.ARCHIVED
    job.updated_by = actor_id
    _revise(db, "job", job, _JOB_FIELDS, actor_id, "archived")
    audit.record(db, action="content.job_archived", actor_id=actor_id, resource_type="job", resource_id=job.id)
    db.commit()
    return job


def list_job_categories(db: Session) -> list[JobCategory]:
    return JobCategoryRepository(db).ordered()


def create_job_category(db: Session, actor_id: uuid.UUID, name: str) -> JobCategory:
    repo = JobCategoryRepository(db)
    name = plain_text(name)
    jc = repo.add_and_flush(JobCategory(name=name, slug=unique_slug(name, repo.slug_taken)))
    audit.record(db, action="content.job_category_created", actor_id=actor_id, resource_type="job_category",
                 resource_id=jc.id)
    db.commit()
    return jc


def rename_job_category(db: Session, actor_id: uuid.UUID, category_id: uuid.UUID, name: str) -> JobCategory:
    """Renames keep the slug, so public filter URLs and bookmarks stay valid."""
    jc = JobCategoryRepository(db).get_for_update(category_id)
    if jc is None:
        raise NotFound("Job category not found.")
    old, jc.name = jc.name, plain_text(name)
    audit.record(db, action="content.job_category_renamed", actor_id=actor_id, resource_type="job_category",
                 resource_id=jc.id, details={"from": old, "to": jc.name})
    db.commit()
    return jc


# ---------------------------------------------------------------------------- scheduled tasks
def run_scheduled_publication(db: Session) -> int:
    due = JobRepository(db).due_scheduled_for_update(utcnow())
    for job in due:
        job.status = ContentStatus.PUBLISHED
        job.published_at = job.publish_at
        emit(db, "job.published", {"job_id": job.id, "slug": job.slug}, dedupe_key=f"job.published:{job.id}")
    db.commit()
    return len(due)


def expire_jobs(db: Session) -> int:
    n = JobRepository(db).expire_past_deadline(utcnow())
    db.commit()
    return n


# ---------------------------------------------------------------------------- pages
def get_published_page(db: Session, slug: str) -> Page:
    page = PageRepository(db).published_by_slug(slug)
    if page is None:
        raise NotFound("Page not found.")
    return page


def list_pages(db: Session) -> list[Page]:
    return PageRepository(db).ordered()


def create_page(db: Session, actor_id: uuid.UUID, data: dict[str, Any]) -> Page:
    note = data.pop("change_note", None)
    repo = PageRepository(db)
    if data.get("slug"):
        if repo.slug_taken(data["slug"]):
            raise Conflict("Slug already in use.", code="SLUG_TAKEN")
        slug = data.pop("slug")
    else:
        data.pop("slug", None)
        slug = unique_slug(data["title"], repo.slug_taken)
    page = repo.add_and_flush(Page(slug=slug, title=plain_text(data["title"]), body=sanitize_html(data.get("body")),
                                   status=ContentStatus.DRAFT, created_by=actor_id, updated_by=actor_id))
    _revise(db, "page", page, _PAGE_FIELDS, actor_id, note or "created")
    audit.record(db, action="content.page_created", actor_id=actor_id, resource_type="page", resource_id=page.id)
    db.commit()
    return page


def update_page(db: Session, actor_id: uuid.UUID, perms: frozenset[str], page_id: uuid.UUID, data: dict[str, Any]) -> Page:
    page = PageRepository(db).get_for_update(page_id)
    if page is None:
        raise NotFound("Page not found.")
    if page.status == ContentStatus.PUBLISHED and "pages.publish" not in perms:
        raise Forbidden("Only publishers can edit published pages.", code="PUBLISHED_READ_ONLY")
    note = data.pop("change_note", None)
    if "title" in data:
        page.title = plain_text(data["title"])
    if "body" in data:
        page.body = sanitize_html(data["body"])
    page.updated_by = actor_id
    _revise(db, "page", page, _PAGE_FIELDS, actor_id, note)
    audit.record(db, action="content.page_updated", actor_id=actor_id, resource_type="page", resource_id=page.id)
    db.commit()
    return page


def set_page_status(db: Session, actor_id: uuid.UUID, page_id: uuid.UUID, status: str) -> Page:
    if status not in (ContentStatus.PUBLISHED, ContentStatus.ARCHIVED, ContentStatus.DRAFT):
        raise BadRequest("Invalid status.")
    page = PageRepository(db).get_for_update(page_id)
    if page is None:
        raise NotFound("Page not found.")
    page.status = status
    if status == ContentStatus.PUBLISHED:
        page.published_at = page.published_at or utcnow()
    page.updated_by = actor_id
    _revise(db, "page", page, _PAGE_FIELDS, actor_id, status.lower())
    audit.record(db, action="content.page_status", actor_id=actor_id, resource_type="page", resource_id=page.id,
                 details={"status": status})
    db.commit()
    return page

