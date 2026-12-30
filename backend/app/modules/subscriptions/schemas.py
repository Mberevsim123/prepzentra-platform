from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.schemas import Kobo, ResponseModel, StrictModel


class ExamSubscriptionPlanIn(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    price_kobo: Kobo = Field(ge=5_000, le=1_000_000_000)  # Paystack will not charge less than 50 naira
    duration_days: int = Field(strict=True, ge=1, le=3650)
    scope_kind: Literal["ALL", "SELECTED"] = "ALL"
    examination_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_scope(self):
        if len(set(self.examination_ids)) != len(self.examination_ids):
            raise ValueError("Examinations must be distinct.")
        if (self.scope_kind == "ALL" and self.examination_ids) or (
            self.scope_kind == "SELECTED" and not self.examination_ids
        ):
            raise ValueError("Selected scope requires examinations; all-exam scope must not list them.")
        return self


class ExamSubscriptionPlanOut(ResponseModel):
    id: uuid.UUID
    name: str
    price_kobo: int
    duration_days: int
    scope_kind: Literal["ALL", "SELECTED"]
    currency: Literal["NGN"]
    status: Literal["DRAFT", "APPROVED", "ARCHIVED"]
    created_by: uuid.UUID
    created_at: datetime
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    owner_approved: bool


class ExamSubscriptionPlanScopeOut(ResponseModel):
    plan_id: uuid.UUID
    scope_kind: Literal["ALL", "SELECTED"]
    examination_ids: list[uuid.UUID]


class ExaminationRef(ResponseModel):
    id: uuid.UUID
    code: str
    name: str


class SubscriptionOfferOut(ResponseModel):
    id: uuid.UUID
    name: str
    price_kobo: int
    currency: str
    duration_days: int
    scope_kind: Literal["ALL", "SELECTED"]
    examinations: list[ExaminationRef]


class SubscriptionCheckoutIn(StrictModel):
    plan_id: uuid.UUID
    expected_price_kobo: Kobo | None = Field(default=None, ge=0, description="Reject checkout if the price differs")


class SubscriptionQuoteOut(ResponseModel):
    plan_id: uuid.UUID
    price_kobo: int
    currency: str
    starts_at: datetime
    ends_at: datetime
    extends_current: bool


class SubscriptionOut(ResponseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    price_kobo: int
    order_id: uuid.UUID
    order_reference: str
    state: Literal["ACTIVE", "UPCOMING", "EXPIRED", "REVOKED"]
    starts_at: datetime
    ends_at: datetime
    revoked_at: datetime | None


class AdminSubscriptionOut(SubscriptionOut):
    user_id: uuid.UUID


class SubscriptionRevokeIn(StrictModel):
    reason: str = Field(min_length=5, max_length=200)


class ExamAccessOut(ResponseModel):
    examination_id: uuid.UUID
    code: str
    name: str
    has_access: bool
    access_until: datetime | None
