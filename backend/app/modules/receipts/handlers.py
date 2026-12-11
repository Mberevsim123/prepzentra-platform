"""Background receipt PDF generation (plan §13.3). Retries reuse the same receipt identity and storage key."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import sha256_hex
from app.core.time import utcnow
from app.events.models import OutboxEvent
from app.events.outbox import emit, handles
from app.integrations.pdf.tools import render_receipt
from app.integrations.storage.provider import get_storage
from app.modules.receipts.repository import ReceiptRepository
from app.workers.isolation import run_isolated


@handles("receipt.issued")
async def generate_receipt_pdf(db: AsyncSession, p: dict[str, Any], ev: OutboxEvent) -> None:
    r = await ReceiptRepository(db).get_for_update(uuid.UUID(p["receipt_id"]))
    if r is None or r.generation_status == "GENERATED":
        return
    r.generation_attempts += 1
    snapshot = dict(r.receipt_snapshot)  # 1. immutable snapshot
    key = f"receipts/{r.user_id}/{r.id}.pdf"  # deterministic destination → retries overwrite the same object
    try:
        pdf = await run_isolated(render_receipt, snapshot)  # 2. render
        await get_storage().put(key, pdf, "application/pdf")  # 3. private storage
    except Exception as exc:
        # Announce the failure durably (this transaction rolls back and the outbox retries the generation).
        from app.core.database import SessionLocal

        async with SessionLocal() as side:
            await emit(side, "receipt.generation_failed",
                       {"receipt_id": r.id, "attempt": r.generation_attempts, "error": type(exc).__name__},
                       dedupe_key=f"receipt.generation_failed:{r.id}:{r.generation_attempts}")
            await side.commit()
        raise
    r.object_key = key
    r.checksum = sha256_hex(pdf)  # 4. checksum
    r.generation_status = "GENERATED"  # 5. status
    r.generated_at = utcnow()
    await emit(db, "receipt.generated", {"receipt_id": r.id, "user_id": r.user_id, "receipt_number": r.receipt_number,
                                   "order_reference": snapshot["order_reference"]},
         dedupe_key=f"receipt.generated:{r.id}")  # 6. notification event
