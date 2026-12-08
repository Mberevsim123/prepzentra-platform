from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field

from app.core.schemas import ResponseModel, StrictModel


class ConsentIn(StrictModel):
    purpose: Literal["marketing_email", "terms_and_privacy", "analytics"]
    granted: bool


class SupportIn(StrictModel):
    category: Literal["general", "payment", "download", "data_request", "account"]
    subject: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=10, max_length=5000)
    order_id: uuid.UUID | None = None


class SupportOut(ResponseModel):
    id: uuid.UUID
    category: str
    subject: str
    status: str
    created_at: datetime


class SupportAdminOut(ResponseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    category: str
    subject: str
    message: str
    order_id: uuid.UUID | None
    status: str
    assigned_to: uuid.UUID | None = None
    resolution: str | None
    created_at: datetime
    updated_at: datetime | None = None


class SupportUpdateIn(StrictModel):
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"]
    resolution: str | None = Field(default=None, max_length=5000)


class DeletionRequestIn(StrictModel):
    confirm: bool
    reason: str | None = Field(default=None, max_length=1000)


class DataExportOut(ResponseModel):
    profile: dict[str, Any]
    orders: list[dict[str, Any]]
    payments: list[dict[str, Any]]
    receipts: list[dict[str, Any]]
    entitlements: list[dict[str, Any]]
    consents: list[dict[str, Any]]
    support_requests: list[dict[str, Any]]


class SupportAssignIn(StrictModel):
    assignee_id: uuid.UUID


class ErasureIn(StrictModel):
    reason: str = Field(min_length=5, max_length=500)
    support_request_id: uuid.UUID | None = Field(default=None, description="Deletion request being fulfilled")
    confirm: Literal[True]
