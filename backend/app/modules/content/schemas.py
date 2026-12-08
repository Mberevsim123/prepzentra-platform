from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, HttpUrl, field_validator

from app.core.schemas import ResponseModel, StrictModel
from app.modules.catalogue.schemas import RefOut

EMPLOYMENT_TYPES = Literal["FULL_TIME", "PART_TIME", "CONTRACT", "INTERNSHIP", "NYSC", "GRADUATE_TRAINEE", "VOLUNTEER"]


def _https_only(v: HttpUrl | None) -> HttpUrl | None:
    if v is not None and v.scheme != "https":
        raise ValueError("external_application_url must use https")
    return v


class JobIn(StrictModel):
    title: str = Field(min_length=3, max_length=200)
    employer_id: uuid.UUID | None = None
    job_category_id: uuid.UUID | None = None
    summary: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=50_000)
    location: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=40)
    employment_type: EMPLOYMENT_TYPES | None = None
    eligibility: str | None = Field(default=None, max_length=10_000)
    application_deadline: datetime | None = None
    application_instructions: str | None = Field(default=None, max_length=10_000)
    external_application_url: HttpUrl | None = None
    change_note: str | None = Field(default=None, max_length=300)

    _https = field_validator("external_application_url")(_https_only)


class JobUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    employer_id: uuid.UUID | None = None
    job_category_id: uuid.UUID | None = None
    summary: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=50_000)
    location: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=40)
    employment_type: EMPLOYMENT_TYPES | None = None
    eligibility: str | None = Field(default=None, max_length=10_000)
    application_deadline: datetime | None = None
    application_instructions: str | None = Field(default=None, max_length=10_000)
    external_application_url: HttpUrl | None = None
    change_note: str | None = Field(default=None, max_length=300)

    _https = field_validator("external_application_url")(_https_only)


class PublishIn(StrictModel):
    publish_at: datetime | None = None


class JobPublicOut(ResponseModel):
    id: uuid.UUID
    title: str
    slug: str
    summary: str | None
    description: str | None
    location: str | None
    state: str | None
    employment_type: str | None
    eligibility: str | None
    application_deadline: datetime | None
    application_instructions: str | None
    external_application_url: str | None
    employer: RefOut | None = None
    category: RefOut | None = None
    published_at: datetime | None
    is_expired: bool = False


class JobAdminOut(JobPublicOut):
    status: str
    publish_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobCategoryIn(StrictModel):
    name: str = Field(min_length=2, max_length=120)


class JobCategoryOut(ResponseModel):
    id: uuid.UUID
    name: str
    slug: str


class PageIn(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=140)
    body: str | None = Field(default=None, max_length=100_000)
    change_note: str | None = Field(default=None, max_length=300)


class PageUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)
    change_note: str | None = Field(default=None, max_length=300)


class PageOut(ResponseModel):
    id: uuid.UUID
    slug: str
    title: str
    body: str | None
    status: str
    published_at: datetime | None
    updated_at: datetime


class RevisionOut(ResponseModel):
    id: uuid.UUID
    revision: int
    snapshot: dict[str, Any]
    change_note: str | None
    changed_by: uuid.UUID | None
    created_at: datetime
