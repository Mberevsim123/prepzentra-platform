from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.schemas import Kobo, ResponseModel, StrictModel


class CartItemIn(StrictModel):
    product_id: uuid.UUID


class CartItemUpdate(StrictModel):
    saved_for_later: bool


class DiscountApplyIn(StrictModel):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")


class CartItemOut(ResponseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    title: str
    slug: str
    unit_price_kobo: int
    discount_kobo: int
    saved_for_later: bool
    available: bool
    file_ready: bool


class CartOut(ResponseModel):
    id: uuid.UUID
    items: list[CartItemOut]
    discount_code: str | None
    discount_error: str | None = None
    subtotal_kobo: int
    discount_kobo: int
    total_kobo: int
    currency: str


class CheckoutIn(StrictModel):
    """Prices are never accepted from clients; the body only carries optional intent confirmation."""

    expected_total_kobo: Kobo | None = Field(default=None, ge=0, description="Reject checkout if the server total differs")


class OrderItemOut(ResponseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    file_version_id: uuid.UUID | None
    product_title_snapshot: str
    product_slug_snapshot: str
    unit_price_kobo: int
    discount_kobo: int


class OrderSubscriptionOut(ResponseModel):
    plan_id: uuid.UUID
    plan_name_snapshot: str
    price_kobo: int
    duration_days: int


class OrderOut(ResponseModel):
    id: uuid.UUID
    sale_kind: Literal["DIGITAL_PRODUCT", "EXAM_SUBSCRIPTION"]
    order_reference: str
    status: str
    subtotal_kobo: int
    discount_kobo: int
    total_kobo: int
    currency: str
    discount_code_snapshot: str | None
    created_at: datetime
    expires_at: datetime
    paid_at: datetime | None
    items: list[OrderItemOut] = []
    subscription: OrderSubscriptionOut | None = None  # set when sale_kind is EXAM_SUBSCRIPTION


class DiscountIn(StrictModel):
    code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_\-]+$")
    description: str | None = Field(default=None, max_length=300)
    kind: Literal["PERCENT", "FIXED"]
    value: Kobo = Field(gt=0)
    min_subtotal_kobo: Kobo = Field(default=0, ge=0)
    max_discount_kobo: Kobo | None = Field(default=None, gt=0)
    max_redemptions: int | None = Field(default=None, gt=0)
    per_user_limit: int = Field(default=1, ge=1, le=100)
    category_id: uuid.UUID | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def _check(self) -> DiscountIn:
        if self.kind == "PERCENT" and not 1 <= self.value <= 100:
            raise ValueError("percent discounts must be between 1 and 100")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class DiscountUpdate(StrictModel):
    status: Literal["ACTIVE", "DISABLED"] | None = None
    ends_at: datetime | None = None
    max_redemptions: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=300)


class DiscountOut(ResponseModel):
    id: uuid.UUID
    code: str
    description: str | None
    kind: str
    value: int
    min_subtotal_kobo: int
    max_discount_kobo: int | None
    max_redemptions: int | None
    redemptions_count: int
    per_user_limit: int
    category_id: uuid.UUID | None
    starts_at: datetime | None
    ends_at: datetime | None
    status: str
