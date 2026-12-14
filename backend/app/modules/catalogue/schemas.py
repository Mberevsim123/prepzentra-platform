from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, field_validator

from app.core.schemas import Kobo, Page, ResponseModel, StrictModel

MAX_PRICE_KOBO = 100_000_000  # ₦1,000,000


class CategoryIn(StrictModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    sort_order: int = Field(default=0, ge=0, le=10_000)


class CategoryUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    status: Literal["ACTIVE", "ARCHIVED"] | None = None


class CategoryOut(ResponseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    slug: str
    description: str | None
    status: str
    sort_order: int


class InstitutionIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    short_name: str | None = Field(default=None, max_length=40)
    state: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=5000)


class InstitutionUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    short_name: str | None = Field(default=None, max_length=40)
    state: str | None = Field(default=None, max_length=40)
    description: str | None = Field(default=None, max_length=5000)


class InstitutionOut(ResponseModel):
    id: uuid.UUID
    name: str
    slug: str
    short_name: str | None
    state: str | None
    description: str | None


class EmployerIn(StrictModel):
    name: str = Field(min_length=2, max_length=200)
    sector: str | None = Field(default=None, max_length=80)
    website: HttpUrl | None = None
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("website")
    @classmethod
    def _https(cls, v: HttpUrl | None) -> HttpUrl | None:
        if v is not None and v.scheme != "https":
            raise ValueError("website must use https")
        return v


class EmployerUpdate(EmployerIn):
    name: str | None = Field(default=None, min_length=2, max_length=200)  # type: ignore[assignment]


class EmployerOut(ResponseModel):
    id: uuid.UUID
    name: str
    slug: str
    sector: str | None
    website: str | None
    description: str | None


ProductType = Literal["study_pack", "past_questions", "practice_test", "study_guide", "bundle"]
Short = Annotated[str, Field(min_length=1, max_length=120)]
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class KeyStat(StrictModel):
    label: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=40)


class ExamOverview(StrictModel):
    intro: str | None = Field(default=None, max_length=3000)
    stats: list[KeyStat] = Field(default_factory=list, max_length=6)
    question_types: list[Short] = Field(default_factory=list, max_length=12)


class FaqItem(StrictModel):
    question: str = Field(min_length=3, max_length=200)
    answer: str = Field(min_length=1, max_length=2000)


class ProductContent(StrictModel):
    """Optional study-pack fields shared by create and update (None = leave unchanged on update)."""
    slug: str | None = Field(default=None, min_length=3, max_length=120, pattern=SLUG_PATTERN)
    product_type: ProductType | None = None
    highlights: list[Short] | None = Field(default=None, max_length=8)
    exam_overview: ExamOverview | None = None
    faqs: list[FaqItem] | None = Field(default=None, max_length=15)
    tags: list[Annotated[str, Field(min_length=1, max_length=40)]] | None = Field(default=None, max_length=15)
    also_category_ids: list[uuid.UUID] | None = Field(default=None, max_length=5)
    job_level: str | None = Field(default=None, max_length=40)
    requirements: str | None = Field(default=None, max_length=300)
    seo_title: str | None = Field(default=None, max_length=70)
    meta_description: str | None = Field(default=None, max_length=170)
    focus_keyword: str | None = Field(default=None, max_length=80)
    canonical_url: str | None = Field(default=None, max_length=500, pattern=r"^https://\S+$")
    noindex: bool | None = None


class ProductIn(ProductContent):
    title: str = Field(min_length=3, max_length=200)
    category_id: uuid.UUID | None = None
    institution_id: uuid.UUID | None = None
    employer_id: uuid.UUID | None = None
    summary: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=50_000)
    exam_type: str | None = Field(default=None, max_length=40)
    exam_year: int | None = Field(default=None, ge=1970, le=2100)
    price_kobo: Kobo = Field(ge=0, le=MAX_PRICE_KOBO)
    download_limit: int | None = Field(default=None, ge=1, le=100)


class ProductUpdate(ProductContent):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    category_id: uuid.UUID | None = None
    institution_id: uuid.UUID | None = None
    employer_id: uuid.UUID | None = None
    summary: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=50_000)
    exam_type: str | None = Field(default=None, max_length=40)
    exam_year: int | None = Field(default=None, ge=1970, le=2100)
    price_kobo: Kobo | None = Field(default=None, ge=0, le=MAX_PRICE_KOBO)
    download_limit: int | None = Field(default=None, ge=1, le=100)


class RefOut(ResponseModel):
    id: uuid.UUID
    name: str
    slug: str


class PreviewOut(ResponseModel):
    id: uuid.UUID
    title: str
    excerpt: str | None
    page_from: int | None
    page_to: int | None
    has_file: bool = False
    status: str


class ProductPublicOut(ResponseModel):
    id: uuid.UUID
    # Published materials can be ordered even when their PDF is being prepared.
    available: bool = True
    file_ready: bool = False
    title: str
    slug: str
    summary: str | None
    description: str | None
    exam_type: str | None
    exam_year: int | None
    price_kobo: int
    currency: str
    page_count: int | None = None
    category: RefOut | None = None
    institution: RefOut | None = None
    employer: RefOut | None = None
    previews: list[PreviewOut] = []
    image_url: str | None = Field(default=None, description="Cover image; null when the product has none")
    published_at: datetime | None
    updated_at: datetime
    product_type: str = "study_pack"
    highlights: list[str] = []
    exam_overview: dict = {}
    faqs: list[dict] = []
    tags: list[str] = []
    also_categories: list[RefOut] = []
    job_level: str | None = None
    requirements: str | None = None
    seo_title: str | None = None
    meta_description: str | None = None
    focus_keyword: str | None = None
    canonical_url: str | None = None
    noindex: bool = False


class ProductAdminOut(ProductPublicOut):
    status: str
    current_file_id: uuid.UUID | None
    download_limit: int | None
    rights_status: str | None = None
    created_at: datetime


class FileOut(ResponseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    version: int
    original_filename: str
    sha256: str
    clean_sha256: str | None
    file_size: int
    page_count: int | None
    scan_status: str
    scan_detail: str | None
    status: str
    created_at: datetime
    processed_at: datetime | None
    published_at: datetime | None


class RightsIn(StrictModel):
    rights_holder: str = Field(min_length=2, max_length=200)
    licence_type: Literal["OWNED", "LICENSED", "PUBLIC_DOMAIN", "AUTHOR_CONSENT"]
    evidence_reference: str = Field(min_length=3, max_length=300)
    evidence_notes: str | None = Field(default=None, max_length=5000)
    valid_until: datetime | None = None


class RightsReviewIn(StrictModel):
    decision: Literal["APPROVED", "REJECTED", "REVOKED"]
    note: str | None = Field(default=None, max_length=2000)


class RightsOut(ResponseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    rights_holder: str
    licence_type: str
    evidence_reference: str
    evidence_notes: str | None
    valid_until: datetime | None
    status: str
    submitted_by: uuid.UUID | None
    reviewed_by: uuid.UUID | None
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class ProductImageOut(ResponseModel):
    product_id: uuid.UUID
    image_url: str
    content_type: str
    sha256: str
    size: int


class PreviewIn(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    excerpt: str | None = Field(default=None, max_length=10_000)
    page_from: int | None = Field(default=None, ge=1, le=10_000)
    page_to: int | None = Field(default=None, ge=1, le=10_000)


class FileRejectIn(StrictModel):
    reason: str = Field(min_length=5, max_length=500)


class ReviewQueueOut(ResponseModel):
    """Everything in the materials workflow that is waiting for a human decision."""

    files_ready_to_publish: list[FileOut]
    files_failed_processing: list[FileOut]
    rights_pending_review: list[RightsOut]
    previews_awaiting_approval: list[PreviewOut]


class MediaOut(ResponseModel):
    """One stored media item: a cover image, an uploaded PDF version or a free-preview excerpt."""
    id: str
    kind: Literal["cover", "pdf", "preview"]
    name: str
    content_type: str | None = None
    size_bytes: int | None = None
    page_count: int | None = None
    status: str
    product_id: uuid.UUID
    product_title: str
    product_status: str
    created_at: datetime
    url: str | None = None


class MediaSummary(ResponseModel):
    covers: int
    pdfs: int
    previews: int


class MediaPage(Page[MediaOut]):
    summary: MediaSummary
