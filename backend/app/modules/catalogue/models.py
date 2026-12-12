from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class ProductStatus:
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class FileStatus:
    QUARANTINED = "QUARANTINED"
    READY = "READY"            # scanned clean + sanitised, awaiting publication
    REJECTED = "REJECTED"
    PUBLISHED = "PUBLISHED"
    SUPERSEDED = "SUPERSEDED"


class ScanStatus:
    PENDING = "PENDING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    ERROR = "ERROR"


class RightsStatus:
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REVOKED = "REVOKED"


PRODUCT_STATUSES = (ProductStatus.DRAFT, ProductStatus.PUBLISHED, ProductStatus.ARCHIVED)
FILE_STATUSES = (FileStatus.QUARANTINED, FileStatus.READY, FileStatus.REJECTED, FileStatus.PUBLISHED,
                 FileStatus.SUPERSEDED)
SCAN_STATUSES = (ScanStatus.PENDING, ScanStatus.CLEAN, ScanStatus.INFECTED, ScanStatus.ERROR)
RIGHTS_STATUSES = (RightsStatus.PENDING, RightsStatus.APPROVED, RightsStatus.REJECTED, RightsStatus.REVOKED)
LICENCE_TYPES = ("OWNED", "LICENSED", "PUBLIC_DOMAIN", "AUTHOR_CONSENT")
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp")
PRODUCT_TYPES = ("study_pack", "past_questions", "practice_test", "study_guide", "bundle")


class Category(UUIDPk, Timestamps, Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint(check_in("status", ("ACTIVE", "ARCHIVED")), name="status_valid"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="not_own_parent"),
        # Sibling names are unique (NULL parent = top level, folded to a sentinel so PostgreSQL < 15 enforces it).
        Index("uq_categories_parent_name",
              text("coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)"), text("lower(name)"),
              unique=True),
        Index("ix_categories_parent_id", "parent_id"),
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(140), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class Institution(UUIDPk, Timestamps, Base):
    __tablename__ = "institutions"
    __table_args__ = (Index("uq_institutions_name", text("lower(name)"), unique=True),)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(40))
    state: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)


class Employer(UUIDPk, Timestamps, Base):
    __tablename__ = "employers"
    __table_args__ = (Index("uq_employers_name", text("lower(name)"), unique=True),)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False)
    sector: Mapped[str | None] = mapped_column(String(80))
    website: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)


class Product(UUIDPk, Timestamps, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price_kobo >= 0", name="price_non_negative"),
        CheckConstraint("currency = 'NGN'", name="currency_ngn"),
        CheckConstraint(check_in("status", PRODUCT_STATUSES), name="status_valid"),
        CheckConstraint("download_limit IS NULL OR download_limit BETWEEN 1 AND 100", name="download_limit_valid"),
        CheckConstraint("exam_year IS NULL OR exam_year BETWEEN 1970 AND 2100", name="exam_year_valid"),
        CheckConstraint("status <> 'PUBLISHED' OR (published_at IS NOT NULL AND current_file_id IS NOT NULL)",
                        name="published_complete"),
        CheckConstraint(f"image_content_type IS NULL OR {check_in('image_content_type', IMAGE_TYPES)}",
                        name="image_type_valid"),
        CheckConstraint("(image_object_key IS NULL) = (image_content_type IS NULL)", name="image_consistent"),
        Index("ix_products_search", "search_vector", postgresql_using="gin"),
        Index("ix_products_public", "status", "published_at"),
        Index("ix_products_created_at", "created_at"),
        Index("ix_products_exam_type_lower", text("lower(exam_type)")),
        CheckConstraint(check_in("product_type", PRODUCT_TYPES), name="product_type_valid"),
        Index("ix_products_also_category_ids", "also_category_ids", postgresql_using="gin"),
    )

    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"), index=True)
    institution_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("institutions.id", ondelete="RESTRICT"), index=True)
    employer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employers.id", ondelete="RESTRICT"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False)
    summary: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    exam_type: Mapped[str | None] = mapped_column(String(40), index=True)
    exam_year: Mapped[int | None] = mapped_column(Integer)
    price_kobo: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="NGN", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=ProductStatus.DRAFT, nullable=False)
    download_limit: Mapped[int | None] = mapped_column(Integer)
    # Study-pack content (edited in the admin editor, shown on the public product page)
    product_type: Mapped[str] = mapped_column(String(24), default="study_pack", server_default="study_pack",
                                              nullable=False)
    highlights: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    exam_overview: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"),
                                                nullable=False)
    faqs: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    tags: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False)
    also_category_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, server_default=text("'{}'::uuid[]"), nullable=False)
    job_level: Mapped[str | None] = mapped_column(String(40))
    requirements: Mapped[str | None] = mapped_column(String(300))
    # SEO
    seo_title: Mapped[str | None] = mapped_column(String(70))
    meta_description: Mapped[str | None] = mapped_column(String(170))
    focus_keyword: Mapped[str | None] = mapped_column(String(80))
    canonical_url: Mapped[str | None] = mapped_column(String(500))
    noindex: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), nullable=False)
    # Cover image (private storage, served through /products/{slug}/image after server-side validation)
    image_object_key: Mapped[str | None] = mapped_column(String(400))
    image_content_type: Mapped[str | None] = mapped_column(String(32))
    image_sha256: Mapped[str | None] = mapped_column(String(64))
    current_file_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("product_files.id", ondelete="RESTRICT", use_alter=True, name="fk_products_current_file")
    )
    published_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(title, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(summary, '') || ' ' || coalesce(exam_type, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(description, '')), 'C')",
            persisted=True,
        ),
    )


class ProductFile(UUIDPk, Base):
    __tablename__ = "product_files"
    __table_args__ = (
        UniqueConstraint("product_id", "version"),
        CheckConstraint("file_size > 0", name="size_positive"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(check_in("status", FILE_STATUSES), name="status_valid"),
        CheckConstraint(check_in("scan_status", SCAN_STATUSES), name="scan_status_valid"),
        CheckConstraint("status NOT IN ('READY','PUBLISHED') OR (scan_status = 'CLEAN' AND clean_object_key IS NOT NULL)",
                        name="publishable_is_clean"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    object_key: Mapped[str] = mapped_column(String(400), nullable=False)        # quarantine object
    clean_object_key: Mapped[str | None] = mapped_column(String(400))           # sanitised object
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    clean_sha256: Mapped[str | None] = mapped_column(String(64))
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(100), default="application/pdf", nullable=False)
    scan_status: Mapped[str] = mapped_column(String(16), default=ScanStatus.PENDING, nullable=False)
    scan_detail: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default=FileStatus.QUARANTINED, nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None]
    published_at: Mapped[datetime | None]


class RightsRecord(UUIDPk, Base):
    """Evidence that materials are authorised for distribution (plan §6.3)."""

    __tablename__ = "rights_records"
    __table_args__ = (
        CheckConstraint(check_in("status", RIGHTS_STATUSES), name="status_valid"),
        CheckConstraint(check_in("licence_type", LICENCE_TYPES), name="licence_type_valid"),
        Index("ix_rights_records_product_status", "product_id", "status"),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), nullable=False)
    rights_holder: Mapped[str] = mapped_column(String(200), nullable=False)
    licence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_reference: Mapped[str] = mapped_column(String(300), nullable=False)
    evidence_notes: Mapped[str | None] = mapped_column(Text)
    valid_until: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(16), default=RightsStatus.PENDING, nullable=False)
    submitted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class Preview(UUIDPk, Base):
    """Approved public preview metadata (plan §6.3)."""

    __tablename__ = "previews"
    __table_args__ = (
        CheckConstraint(check_in("status", ("DRAFT", "APPROVED")), name="status_valid"),
        CheckConstraint("(page_from IS NULL) = (page_to IS NULL)", name="page_range_complete"),
        CheckConstraint("page_from IS NULL OR (page_from >= 1 AND page_to >= page_from)", name="page_range_valid"),
    )
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text)
    page_from: Mapped[int | None] = mapped_column(Integer)
    page_to: Mapped[int | None] = mapped_column(Integer)
    object_key: Mapped[str | None] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
