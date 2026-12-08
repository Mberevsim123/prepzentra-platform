from __future__ import annotations

from typing import Any

from app.core.schemas import ResponseModel


class ReceiptOut(ResponseModel):
    id: str
    receipt_number: str
    order_id: str
    payment_id: str
    amount_kobo: int
    currency: str
    issued_at: str
    generation_status: str
    download_available: bool
    snapshot: dict[str, Any]
