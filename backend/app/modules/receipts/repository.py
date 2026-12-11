"""Receipt data access."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select

from app.core.repository import Repository
from app.modules.receipts.models import Receipt, receipt_number_seq


class ReceiptRepository(Repository[Receipt]):
    model = Receipt

    async def for_payment(self, payment_id: uuid.UUID) -> Receipt | None:
        return await self.db.scalar(select(Receipt).where(Receipt.payment_id == payment_id))

    async def next_number(self) -> int:
        return int(await self.db.scalar(select(receipt_number_seq.next_value())))

    def user_stmt(self, user_id: uuid.UUID) -> Select:
        return select(Receipt).where(Receipt.user_id == user_id).order_by(Receipt.issued_at.desc())

    async def for_user(self, user_id: uuid.UUID) -> list[Receipt]:
        return await self.all(self.user_stmt(user_id))

    def admin_stmt(self, *, user_id: uuid.UUID | None, order_id: uuid.UUID | None,
                   generation_status: str | None, receipt_number: str | None) -> Select:
        stmt = select(Receipt)
        for col, value in ((Receipt.user_id, user_id), (Receipt.order_id, order_id),
                           (Receipt.generation_status, generation_status)):
            if value is not None:
                stmt = stmt.where(col == value)
        if receipt_number is not None:  # either the 8-digit number or an older full receipt number
            stmt = stmt.where((Receipt.short_number == receipt_number) | (Receipt.receipt_number == receipt_number))
        return stmt.order_by(Receipt.issued_at.desc())

    async def count_not_generated(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(Receipt)
                              .where(Receipt.generation_status != "GENERATED")) or 0
