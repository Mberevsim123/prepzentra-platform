from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class ContentStatus:
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    PUBLISHED = "PUBLISHED"
    EXPIRED = "EXPIRED"
    ARCHIVED = "ARCHIVED"


CONTENT_STATUSES = (ContentStatus.DRAFT, ContentStatus.SCHEDULED, ContentStatus.PUBLISHED, ContentStatus.EXPIRED,
                    ContentStatus.ARCHIVED)
EMPLOYMENT_TYPES = ("FULL_TIME", "PART_TIME", "CONTRACT", "INTERNSHIP", "NYSC", "GRADUATE_TRAINEE", "VOLUNTEER")


class JobCategory(UUIDPk, Base):
    __tablename__ = "job_categories"
    __table_args__ = (Index("uq_job_categories_name", text("lower(name)"), unique=True),)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)


class Job(UUIDPk, Timestamps, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_search", "search_vector", postgresql_using="gin"),
        Index("ix_jobs_public", "status", "publish_at", "application_deadline"),
        Index("ix_jobs_scheduled", "publish_at", postgresql_where="status = 'SCHEDULED'"),
        Index("ix_jobs_created_at", "created_at"),
        Index("ix_jobs_state_lower", text("lower(state)")),
        CheckConstraint(check_in("status", CONTENT_STATUSES), name="status_valid"),
        CheckConstraint(f"employment_type IS NULL OR {check_in('employment_type', EMPLOYMENT_TYPES)}",
                        name="employment_type_valid"),
        CheckConstraint("status <> 'SCHEDULED' OR publish_at IS NOT NULL", name="scheduled_has_time"),
        CheckConstraint("external_application_url IS NULL OR external_application_url LIKE 'https://%'",
                        name="application_url_https"),
    )

    employer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employers.id", ondelete="RESTRICT"), index=True)
    job_category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("job_categories.id", ondelete="RESTRICT"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False)
    summary: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(40), index=True)
    employment_type: Mapped[str | None] = mapped_column(String(32))
    eligibility: Mapped[str | None] = mapped_column(Text)
    application_deadline: Mapped[datetime | None]
    application_instructions: Mapped[str | None] = mapped_column(Text)
    external_application_url: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default=ContentStatus.DRAFT, nullable=False)
    publish_at: Mapped[datetime | None]
    published_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(summary, '') || ' ' || coalesce(location, '') || ' ' || "
            "coalesce(state, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(description, '') || ' ' || coalesce(eligibility, '')), 'C')",
            persisted=True,
        ),
    )


class Page(UUIDPk, Timestamps, Base):
    __tablename__ = "pages"
    __table_args__ = (
        CheckConstraint(check_in("status", (ContentStatus.DRAFT, ContentStatus.PUBLISHED, ContentStatus.ARCHIVED)),
                        name="status_valid"),
        Index("ix_pages_updated_at", "updated_at"),
    )
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=ContentStatus.DRAFT, nullable=False)
    published_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ContentRevision(UUIDPk, Base):
    __tablename__ = "content_revisions"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", "revision"),
        CheckConstraint(check_in("entity_type", ("job", "page")), name="entity_type_valid"),
        CheckConstraint("revision >= 1", name="revision_positive"),
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(nullable=False)  # covered by the unique (type, id, revision) index
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    change_note: Mapped[str | None] = mapped_column(String(300))
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
