from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator


class JobInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    employer_id: UUID
    category_id: UUID
    slug: str = Field(min_length=1, max_length=180, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=250)
    location: str = Field(min_length=1, max_length=250)
    eligibility: str = Field(min_length=1, max_length=20000)
    application_url: AnyHttpUrl
    deadline: datetime
    publish_at: datetime | None = None

    @field_validator("deadline", "publish_at")
    @classmethod
    def aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Timezone is required")
            return value.astimezone(UTC)
        return None


class PageInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    slug: str = Field(min_length=1, max_length=180, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    title: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=100000)


class WorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["submit", "publish", "return", "archive"]


class JobOutput(BaseModel):
    id: UUID
    employer_id: UUID
    category_id: UUID
    slug: str
    title: str
    location: str
    eligibility: str
    application_url: str
    deadline: datetime
    publish_at: datetime | None
    status: Literal["draft", "review", "scheduled", "published", "archived"]
    created_at: datetime


class PageOutput(BaseModel):
    id: UUID
    slug: str
    title: str
    body: str
    status: Literal["draft", "review", "published", "archived"]
    created_at: datetime
