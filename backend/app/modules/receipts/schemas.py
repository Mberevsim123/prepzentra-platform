from __future__ import annotations

from typing import Any

from app.core.schemas import ResponseModel


class ReceiptOut(ResponseModel):
    id: str
    receipt_number: str
    short_number: str  # the 8-digit receipt ID shown to people
    payment_short_ref: str | None = None  # the 8-digit payment ID
    order_ref: str | None = None  # the order's short reference (PZ + 6)
    order_id: str
    payment_id: str
    amount_kobo: int
    currency: str
    issued_at: str
    generation_status: str
    download_available: bool
    snapshot: dict[str, Any]
