"""Receipt issuance (plan §13). Receipts are created only inside the verified-payment transaction."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import Conflict, NotFound
from app.core.schemas import PageParams
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.audit import service as audit
from app.modules.receipts.models import Receipt
from app.modules.receipts.repository import ReceiptRepository
from app.modules.receipts.schemas import ReceiptOut


async def issue_receipt(db: AsyncSession, order: Any, payment: Any, items: Sequence[Any]) -> Receipt:
    """`order`, `payment` and `items` are the caller's rows; only their attributes are read (no model coupling)."""
    repo = ReceiptRepository(db)
    existing = await repo.for_payment(payment.id)
    if existing is not None:
        return existing  # UNIQUE(payment_id) — one receipt per verified payment
    issued_at = utcnow()
    seq = await repo.next_number()
    if seq > 99_999_999:
        raise RuntimeError("Receipt numbers are exhausted (8 digits).")
    number = f"{seq:08d}"  # exactly 8 digits, e.g. 00000042 (older receipts kept their PZ-RCT-… numbers)
    snapshot: dict[str, Any] = {
        "receipt_number": number,
        "issued_at": issued_at.isoformat(),
        "seller": {"name": settings.SELLER_NAME, "address": settings.SELLER_ADDRESS, "email": settings.SELLER_EMAIL,
                   "tax_id": settings.SELLER_TAX_ID},
        "buyer": {"name": order.buyer_name_snapshot, "email": order.buyer_email_snapshot, "user_id": str(order.user_id)},
        "order_reference": order.order_reference,
        "payment_reference": getattr(payment, "short_ref", None) or payment.reference,
        "payment_channel": payment.channel,
        "payment_date": (payment.paid_at or issued_at).isoformat(),
        "items": [{"title": i.product_title_snapshot, "unit_price_kobo": i.unit_price_kobo,
                   "discount_kobo": i.discount_kobo, "line_total_kobo": i.unit_price_kobo - i.discount_kobo}
                  for i in items],
        "subtotal_kobo": order.subtotal_kobo,
        "discount_kobo": order.discount_kobo,
        "discount_code": order.discount_code_snapshot,
        "total_paid_kobo": payment.amount_kobo,
        "currency": payment.currency,
        "tax": {"note": settings.TAX_NOTE, "vat_kobo": 0},
    }
    return await repo.add_and_flush(Receipt(
        id=uuid.uuid4(), payment_id=payment.id, order_id=order.id, user_id=order.user_id, receipt_number=number, short_number=number,
        amount_kobo=payment.amount_kobo, currency=payment.currency, receipt_snapshot=snapshot,
        generation_status="PENDING", issued_at=issued_at))


def receipt_out(r: Receipt) -> ReceiptOut:
    return ReceiptOut(id=str(r.id), receipt_number=r.receipt_number, short_number=r.short_number,
                      payment_short_ref=r.payment_short_ref, order_ref=r.order_ref, order_id=str(r.order_id),
                      payment_id=str(r.payment_id), amount_kobo=r.amount_kobo, currency=r.currency,
                      issued_at=r.issued_at.isoformat(), generation_status=r.generation_status,
                      download_available=r.generation_status == "GENERATED", snapshot=r.receipt_snapshot)


async def list_my_receipts(db: AsyncSession, user_id: uuid.UUID, params: PageParams) -> dict[str, Any]:
    repo = ReceiptRepository(db)
    return await repo.page(repo.user_stmt(user_id), params, lambda rows: [receipt_out(r) for r in rows])


async def receipts_for_export(db: AsyncSession, user_id: uuid.UUID) -> list[Receipt]:
    return await ReceiptRepository(db).for_user(user_id)


async def get_receipt(db: AsyncSession, receipt_id: uuid.UUID, user_id: uuid.UUID, read_all: bool) -> Receipt:
    r = await ReceiptRepository(db).get(receipt_id)
    if r is None or (r.user_id != user_id and not read_all):
        raise NotFound("Receipt not found.")  # no existence leak across accounts
    return r


async def view_receipt(db: AsyncSession, receipt_id: uuid.UUID, actor_id: uuid.UUID, read_all: bool) -> ReceiptOut:
    r = await get_receipt(db, receipt_id, actor_id, read_all)
    if r.user_id != actor_id:  # staff access to a customer's financial record is always audited
        audit.record(db, action="receipts.staff_viewed", actor_id=actor_id, resource_type="receipt", resource_id=r.id)
        await db.commit()
    return receipt_out(r)


@dataclass(frozen=True)
class ReceiptFile:
    object_key: str
    filename: str
    checksum: str | None


async def download_receipt(db: AsyncSession, receipt_id: uuid.UUID, actor_id: uuid.UUID, read_all: bool) -> ReceiptFile:
    r = await get_receipt(db, receipt_id, actor_id, read_all)
    if r.generation_status != "GENERATED" or not r.object_key:
        raise Conflict("The receipt PDF is still being generated.", code="RECEIPT_NOT_READY", headers={"Retry-After": "10"})
    audit.record(db, action="receipts.downloaded", actor_id=actor_id, resource_type="receipt", resource_id=r.id)
    await db.commit()
    return ReceiptFile(object_key=r.object_key, filename=f"{r.receipt_number}.pdf", checksum=r.checksum)


# ------------------------------------------------------------------------------------------ administration
async def list_receipts(db: AsyncSession, params: PageParams, **filters: Any) -> dict[str, Any]:
    repo = ReceiptRepository(db)
    return await repo.page(repo.admin_stmt(**filters), params, lambda rows: [receipt_out(r) for r in rows])


async def regenerate_receipt(db: AsyncSession, actor_id: uuid.UUID, receipt_id: uuid.UUID) -> ReceiptOut:
    """Re-render the PDF from the immutable snapshot (failed generation, lost object). The receipt number, amounts
    and snapshot never change — the database trigger forbids it."""
    r = await ReceiptRepository(db).get_for_update(receipt_id)
    if r is None:
        raise NotFound("Receipt not found.")
    r.generation_status = "PENDING"
    await emit(db, "receipt.issued", {"receipt_id": r.id, "user_id": r.user_id}, dedupe_key=f"receipt.regenerate:{uuid.uuid4()}")
    audit.record(db, action="receipts.regeneration_requested", actor_id=actor_id, resource_type="receipt",
                 resource_id=r.id)
    await db.commit()
    return receipt_out(r)


async def pending_receipt_count(db: AsyncSession) -> int:
    return await ReceiptRepository(db).count_not_generated()
