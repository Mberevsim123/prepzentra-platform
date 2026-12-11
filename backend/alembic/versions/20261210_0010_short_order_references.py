"""Short order references: PZ + 6 letters/digits (8 characters, e.g. PZ7K3M9Q).

Existing orders get a new unique short reference; their previous long reference is kept in `legacy_reference`
(it appears in already-issued receipts, sent e-mails and Paystack metadata, and stays searchable). Order UUIDs and
every foreign key are unchanged.

Revision ID: 0010
Revises: 0009
"""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I: easy to read out and type


def _short() -> str:
    return "PZ" + "".join(secrets.choice(ALPHABET) for _ in range(6))


def upgrade() -> None:
    conn = op.get_bind()
    op.add_column("orders", sa.Column("legacy_reference", sa.String(40), nullable=True))
    used = {r[0] for r in conn.execute(sa.text("SELECT order_reference FROM orders"))}
    rows = conn.execute(sa.text("SELECT id, order_reference FROM orders WHERE order_reference !~ '^PZ[A-Z0-9]{6}$' "
                                "ORDER BY created_at")).all()
    for oid, old in rows:
        ref = _short()
        while ref in used:
            ref = _short()
        used.add(ref)
        conn.execute(sa.text("UPDATE orders SET legacy_reference = :old, order_reference = :new WHERE id = :id"),
                     {"old": old, "new": ref, "id": oid})
    op.create_check_constraint("ck_orders_reference_format", "orders", "order_reference ~ '^PZ[A-Z0-9]{6}$'")
    op.create_index("ix_orders_legacy_reference", "orders", ["legacy_reference"],
                    postgresql_where=sa.text("legacy_reference IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_orders_legacy_reference", table_name="orders")
    op.drop_constraint("ck_orders_reference_format", "orders", type_="check")
    op.execute("UPDATE orders SET order_reference = legacy_reference WHERE legacy_reference IS NOT NULL")
    op.drop_column("orders", "legacy_reference")
