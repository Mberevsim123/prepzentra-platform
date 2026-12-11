"""Short 8-digit references: payments.short_ref and receipts.short_number.

Existing rows keep their UUIDs and their original long reference / receipt number (Paystack and issued receipts
know those); the short value is added beside them. Payments get a unique random 8-digit value; receipts take the
8-digit form of their sequence number (PZ-RCT-2026-000007 -> 00000007), which is unique because every receipt number
came from the same sequence. Once set, a receipt's short number is protected by the immutability trigger.

Revision ID: 0009
Revises: 0008
"""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

PROTECT_RECEIPT = """
CREATE OR REPLACE FUNCTION protect_receipt() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'receipts cannot be deleted';
    END IF;
    IF NEW.receipt_snapshot IS DISTINCT FROM OLD.receipt_snapshot
       OR NEW.receipt_number IS DISTINCT FROM OLD.receipt_number
       OR NEW.payment_id IS DISTINCT FROM OLD.payment_id
       OR NEW.order_id IS DISTINCT FROM OLD.order_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.amount_kobo IS DISTINCT FROM OLD.amount_kobo
       OR NEW.currency IS DISTINCT FROM OLD.currency
       OR NEW.issued_at IS DISTINCT FROM OLD.issued_at
       {extra} THEN
        RAISE EXCEPTION 'receipt financial record is immutable';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


def _eight() -> str:
    return str(secrets.randbelow(9) + 1) + "".join(str(secrets.randbelow(10)) for _ in range(7))


def upgrade() -> None:
    conn = op.get_bind()
    op.add_column("payments", sa.Column("short_ref", sa.String(8), nullable=True))
    used = {r[0] for r in conn.execute(sa.text("SELECT reference FROM payments"))}
    for (pid,) in conn.execute(sa.text("SELECT id FROM payments ORDER BY created_at")).all():
        ref = _eight()
        while ref in used:
            ref = _eight()
        used.add(ref)
        conn.execute(sa.text("UPDATE payments SET short_ref = :r WHERE id = :i"), {"r": ref, "i": pid})
    op.alter_column("payments", "short_ref", nullable=False)
    op.create_unique_constraint("uq_payments_short_ref", "payments", ["short_ref"])
    op.create_check_constraint("ck_payments_short_ref_digits", "payments", "short_ref ~ '^[0-9]{8}$'")

    op.add_column("receipts", sa.Column("short_number", sa.String(8), nullable=True))
    conn.execute(sa.text(
        "UPDATE receipts SET short_number = lpad(ltrim(substring(receipt_number from '([0-9]+)$'), '0'), 8, '0')"))
    op.alter_column("receipts", "short_number", nullable=False)
    op.create_unique_constraint("uq_receipts_short_number", "receipts", ["short_number"])
    op.create_check_constraint("ck_receipts_short_number_digits", "receipts", "short_number ~ '^[0-9]{8}$'")
    op.execute(PROTECT_RECEIPT.format(extra="OR NEW.short_number IS DISTINCT FROM OLD.short_number"))


def downgrade() -> None:
    op.execute(PROTECT_RECEIPT.format(extra=""))
    op.drop_constraint("ck_receipts_short_number_digits", "receipts", type_="check")
    op.drop_constraint("uq_receipts_short_number", "receipts", type_="unique")
    op.drop_column("receipts", "short_number")
    op.drop_constraint("ck_payments_short_ref_digits", "payments", type_="check")
    op.drop_constraint("uq_payments_short_ref", "payments", type_="unique")
    op.drop_column("payments", "short_ref")
