"""Receipt data access."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, select

from app.core.repository import Repository
from app.modules.receipts.models import Receipt, receipt_number_seq


class ReceiptRepository(Repository[Receipt]):
    model = Receipt

    def for_payment(self, payment_id: uuid.UUID) -> Receipt | None:
        return self.db.scalar(select(Receipt).where(Receipt.payment_id == payment_id))

    def next_number(self) -> int:
        return int(self.db.scalar(select(receipt_number_seq.next_value())))

    def user_stmt(self, user_id: uuid.UUID) -> Select:
        return select(Receipt).where(Receipt.user_id == user_id).order_by(Receipt.issued_at.desc())

    def for_user(self, user_id: uuid.UUID) -> list[Receipt]:
        return self.all(self.user_stmt(user_id))
