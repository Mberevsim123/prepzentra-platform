"""Editorial rules and public visibility for jobs and pages."""

import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.content import repository as repo
from app.modules.content.models import ContentRevision, Job, Page
from app.modules.content.schemas import JobInput, PageInput
from app.modules.identity.errors import IdentityError
from app.modules.identity.policies import require_permission
from app.modules.identity.service import RequestContext, audit, current_session


def now() -> datetime:
    return datetime.now(UTC)


def authorize(db: Session, context: RequestContext, permission: str):
    session, actor = current_session(context, db)
    require_permission(db, session, permission)
    return actor


def authorize_read(db: Session, context: RequestContext):
    """Let editors and publishers inspect content without granting edit rights."""
    session, actor = current_session(context, db)
    try:
        require_permission(db, session, "content.edit")
    except IdentityError as exc:
        if exc.status_code != 403:
            raise
        require_permission(db, session, "content.publish")
    return actor


def serialize(item):
    if isinstance(item, Job):
        fields = (
            "id",
            "employer_id",
            "category_id",
            "slug",
            "title",
            "location",
            "eligibility",
            "application_url",
            "deadline",
            "publish_at",
            "status",
            "created_at",
        )
    else:
        fields = ("id", "slug", "title", "body", "status", "created_at")
    return {name: getattr(item, name) for name in fields}


def revision(db: Session, item, actor_id, action: str) -> None:
    repo.add(
        db,
        ContentRevision(
            kind="job" if isinstance(item, Job) else "page",
            object_id=item.id,
            actor_id=actor_id,
            action=action,
            snapshot=json.dumps(serialize(item), default=str),
        ),
    )


def persist(db: Session) -> None:
    try:
        repo.commit(db)
    except IntegrityError:
        repo.rollback(db)
        raise IdentityError(409, "Content conflicts with an existing record") from None


def validate_job(body: JobInput, db: Session) -> None:
    if not repo.references_exist(db, body.employer_id, body.category_id):
        raise IdentityError(422, "Unknown employer or category")
    if body.deadline <= now():
        raise IdentityError(422, "Deadline must be in the future")
    if body.publish_at is not None and body.publish_at >= body.deadline:
        raise IdentityError(422, "Publishing must be before the deadline")


def create(db: Session, context: RequestContext, body: JobInput | PageInput):
    actor = authorize(db, context, "content.edit")
    item: Job | Page
    if isinstance(body, JobInput):
        validate_job(body, db)
        data = body.model_dump(mode="json")
        data["employer_id"], data["category_id"] = body.employer_id, body.category_id
        data["deadline"], data["publish_at"] = body.deadline, body.publish_at
        item = Job(**data, status="draft")
    else:
        item = Page(**body.model_dump(), status="draft")
    repo.add(db, item)
    try:
        repo.flush(db)
        revision(db, item, actor.id, "created")
        audit(db, context, "content_created", actor.id, target=str(item.id))
        persist(db)
    except IntegrityError:
        repo.rollback(db)
        raise IdentityError(409, "Content conflicts with an existing record") from None
    return serialize(item)


def update(db: Session, context: RequestContext, model, item_id: UUID, body: JobInput | PageInput):
    actor = authorize(db, context, "content.edit")
    item = repo.by_id(db, model, item_id, lock=True)
    if item is None:
        raise IdentityError(404, "Not found")
    if item.status != "draft":
        raise IdentityError(409, "Only drafts can be edited")
    if isinstance(body, JobInput):
        validate_job(body, db)
    for key, value in body.model_dump().items():
        if key == "application_url":
            value = str(value)
        setattr(item, key, value)
    revision(db, item, actor.id, "updated")
    audit(db, context, "content_updated", actor.id, target=str(item.id))
    persist(db)
    return serialize(item)


def transition(db: Session, context: RequestContext, model, item_id: UUID, action: str):
    permission = "content.edit" if action == "submit" else "content.publish"
    actor = authorize(db, context, permission)
    item = repo.by_id(db, model, item_id, lock=True)
    if item is None:
        raise IdentityError(404, "Not found")
    if action == "submit" and item.status == "draft":
        item.status = "review"
    elif action == "return" and item.status in ("review", "scheduled", "published"):
        item.status = "draft"
    elif action == "archive" and item.status in ("draft", "review", "scheduled", "published"):
        item.status = "archived"
    elif action == "publish" and item.status == "review":
        if isinstance(item, Job):
            if item.deadline <= now():
                raise IdentityError(409, "Expired jobs cannot be published")
            item.status = (
                "scheduled" if item.publish_at and item.publish_at > now() else "published"
            )
        else:
            item.status = "published"
    else:
        raise IdentityError(409, "Invalid workflow transition")
    revision(db, item, actor.id, action)
    audit(db, context, "content_" + action, actor.id, target=str(item.id))
    persist(db)
    return serialize(item)


def remove(db: Session, context: RequestContext, model, item_id: UUID):
    actor = authorize(db, context, "content.edit")
    item = repo.by_id(db, model, item_id, lock=True)
    if item is None:
        raise IdentityError(404, "Not found")
    if item.status != "draft":
        raise IdentityError(409, "Only drafts can be deleted")
    revision(db, item, actor.id, "deleted")
    audit(db, context, "content_deleted", actor.id, target=str(item.id))
    repo.delete(db, item)
    persist(db)


def admin_list(db: Session, context: RequestContext, model, limit: int, offset: int):
    authorize_read(db, context)
    return [serialize(item) for item in repo.admin_list(db, model, limit, offset)]


def admin_get(db: Session, context: RequestContext, model, item_id: UUID):
    authorize_read(db, context)
    item = repo.by_id(db, model, item_id)
    if item is None:
        raise IdentityError(404, "Not found")
    return serialize(item)


def list_jobs(db: Session, limit: int, offset: int, query: str | None = None):
    return [serialize(item) for item in repo.public_jobs(db, now(), limit, offset, query)]


def get_job(db: Session, slug: str):
    item = repo.public_job_by_slug(db, slug, now())
    if item is None:
        raise IdentityError(404, "Not found")
    return serialize(item)


def get_page(db: Session, slug: str):
    item = repo.public_page_by_slug(db, slug)
    if item is None:
        raise IdentityError(404, "Not found")
    return serialize(item)


def search_pages(db: Session, query: str, limit: int, offset: int):
    return [serialize(item) for item in repo.search_pages(db, query, limit, offset)]


def search_jobs(db: Session, query: str, limit: int, offset: int):
    return [serialize(item) for item in repo.search_jobs(db, query, now(), limit, offset)]


def publish_due_jobs(db: Session) -> int:
    """Publish approved scheduled jobs, never publishing a job past its deadline."""
    current = now()
    jobs = repo.due_jobs(db, current)
    for item in jobs:
        item.status = "published" if item.deadline > current else "archived"
        revision(db, item, None, "scheduled_publish" if item.status == "published" else "expired")
    if jobs:
        persist(db)
    return len(jobs)
