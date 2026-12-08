"""Validated catalogue API inputs and public response shapes."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Slug = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CategoryInput(Input):
    name: Name
    slug: Slug
    parent_id: uuid.UUID | None = None


class OrganisationInput(Input):
    name: Name
    slug: Slug
    description: str = Field(default="", max_length=10000)


class ProductInput(Input):
    category_id: uuid.UUID
    institution_id: uuid.UUID | None = None
    employer_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=250)
    slug: Slug
    description: str = Field(default="", max_length=20000)
    price_kobo: int = Field(ge=0, le=2147483647, strict=True)


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CategoryOutput(Output):
    id: uuid.UUID
    name: str
    slug: str
    parent_id: uuid.UUID | None


class OrganisationOutput(Output):
    id: uuid.UUID
    name: str
    slug: str
    description: str


class ProductOutput(Output):
    id: uuid.UUID
    category_id: uuid.UUID
    institution_id: uuid.UUID | None
    employer_id: uuid.UUID | None
    title: str
    slug: str
    description: str
    price_kobo: int
    status: str
    created_at: datetime


class RightsInput(Input):
    status: str = Field(pattern=r"^(licensed|revoked)$")
    evidence_reference: str = Field(min_length=1, max_length=512)
