"""Distinguish order sale types; no subscription checkout is enabled.

Revision ID: 0042
Revises: 0041
"""

import sqlalchemy as sa
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders", sa.Column("sale_kind", sa.String(24), nullable=False, server_default="DIGITAL_PRODUCT")
    )
    op.create_check_constraint(
        op.f("ck_orders_sale_kind_valid"), "orders", "sale_kind IN ('DIGITAL_PRODUCT', 'EXAM_SUBSCRIPTION')"
    )


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(sa.text("SELECT EXISTS (SELECT 1 FROM orders WHERE sale_kind <> 'DIGITAL_PRODUCT')"))
        .scalar()
    ):
        raise RuntimeError("Cannot remove the sale type while subscription orders exist.")
    op.drop_constraint(op.f("ck_orders_sale_kind_valid"), "orders", type_="check")
    op.drop_column("orders", "sale_kind")
