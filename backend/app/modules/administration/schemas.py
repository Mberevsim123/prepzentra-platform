from __future__ import annotations

from typing import Any

from pydantic import Field

from app.core.schemas import ResponseModel, StrictModel
from app.modules.identity.schemas import UserOut


class MfaResetIn(StrictModel):
    reason: str = Field(min_length=5, max_length=500)


class CustomerOverviewOut(ResponseModel):
    """One-screen customer view. Sections the viewer is not permitted to see are omitted (null), not empty."""

    user: UserOut
    orders: dict[str, Any] | None = None
    payments: dict[str, Any] | None = None
    entitlements: dict[str, Any] | None = None
    receipts: dict[str, Any] | None = None
    support_requests: dict[str, Any] | None = None


class DashboardOut(ResponseModel):
    """Work queues for the signed-in staff member, limited to what their permissions cover."""

    materials: dict[str, int] | None = None
    finance: dict[str, int] | None = None
    fulfilment: dict[str, int] | None = None
    support: dict[str, int] | None = None
    operations: dict[str, int] | None = None
