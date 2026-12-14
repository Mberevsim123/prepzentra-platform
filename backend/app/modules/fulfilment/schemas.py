from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.schemas import StrictModel


class RedeemIn(StrictModel):
    token: str = Field(min_length=20, max_length=200)


class EntitlementStatusIn(StrictModel):
    status: Literal["ACTIVE", "REVOKED"]
    reason: str = Field(min_length=3, max_length=200)


class EntitlementOut(BaseModel):
    id: str
    product_id: str
    title: str
    slug: str
    order_id: str
    order_reference: str
    file_version: int | None
    status: str
    download_limit: int
    downloads_used: int
    downloads_remaining: int
    ready: bool
    created_at: str


class GrantOut(BaseModel):
    token: str
    expires_at: str
    redeem_url: str
    method: str = "POST"


class DownloadEventOut(BaseModel):
    id: str
    event: str
    user_id: str | None
    entitlement_id: str | None
    detail: str | None
    ip_address: str | None
    created_at: str


class EntitlementAdminOut(EntitlementOut):
    user_id: str
    watermark_status: str
    revoke_reason: str | None


class ExtraDownloadsIn(StrictModel):
    additional: int = Field(ge=1, le=20, description="Downloads to add to the current limit (total capped at 100)")
    reason: str = Field(min_length=5, max_length=200)
