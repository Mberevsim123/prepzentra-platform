"""Database operations for the content module."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.modules.content.models import Job, Page


def add(db: Session, value) -> None:
    db.add(value)


def flush(db: Session) -> None:
    db.flush()


def commit(db: Session) -> None:
    db.commit()


def rollback(db: Session) -> None:
    db.rollback()


def delete(db: Session, value) -> None:
    db.delete(value)


def by_id(db: Session, model, item_id: UUID, lock: bool = False):
    statement = select(model).where(model.id == item_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def public_jobs(db: Session, now: datetime, limit: int, offset: int, query: str | None = None):
    stmt = select(Job).where(
        Job.status == "published",
        Job.deadline > now,
        or_(Job.publish_at.is_(None), Job.publish_at <= now),
    )
    if query:
        vector = func.to_tsvector(
            literal_column("'english'::regconfig"),
            Job.title
            + literal_column("' '")
            + Job.location
            + literal_column("' '")
            + Job.eligibility,
        )
        stmt = stmt.where(vector.op("@@")(func.plainto_tsquery("english", query)))
    return list(
        db.scalars(stmt.order_by(Job.created_at.desc(), Job.id).limit(limit).offset(offset))
    )


def public_job_by_slug(db: Session, slug: str, now: datetime):
    return db.scalar(
        select(Job).where(
            Job.slug == slug,
            Job.status == "published",
            Job.deadline > now,
            or_(Job.publish_at.is_(None), Job.publish_at <= now),
        )
    )


def public_page_by_slug(db: Session, slug: str):
    return db.scalar(select(Page).where(Page.slug == slug, Page.status == "published"))


def search_pages(db: Session, query: str, limit: int, offset: int):
    vector = func.to_tsvector(
        literal_column("'english'::regconfig"), Page.title + literal_column("' '") + Page.body
    )
    stmt = select(Page).where(
        Page.status == "published", vector.op("@@")(func.plainto_tsquery("english", query))
    )
    return list(
        db.scalars(stmt.order_by(Page.title.collate("C"), Page.id).limit(limit).offset(offset))
    )


def search_jobs(db: Session, query: str, now: datetime, limit: int, offset: int):
    vector = func.to_tsvector(
        literal_column("'english'::regconfig"),
        Job.title + literal_column("' '") + Job.location + literal_column("' '") + Job.eligibility,
    )
    stmt = select(Job).where(
        Job.status == "published",
        Job.deadline > now,
        or_(Job.publish_at.is_(None), Job.publish_at <= now),
        vector.op("@@")(func.plainto_tsquery("english", query)),
    )
    return list(
        db.scalars(stmt.order_by(Job.title.collate("C"), Job.id).limit(limit).offset(offset))
    )


def admin_list(db: Session, model, limit: int, offset: int):
    return list(
        db.scalars(
            select(model).order_by(model.created_at.desc(), model.id).limit(limit).offset(offset)
        )
    )


def due_jobs(db: Session, now: datetime):
    return list(
        db.scalars(
            select(Job)
            .where(Job.status == "scheduled", Job.publish_at <= now)
            .with_for_update(skip_locked=True)
        )
    )


def references_exist(db: Session, employer_id: UUID, category_id: UUID) -> bool:
    from app.modules.catalogue.models import Category, Employer

    return db.get(Employer, employer_id) is not None and db.get(Category, category_id) is not None
