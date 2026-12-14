"""Allow paid orders to wait for a published PDF.

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("order_items", "file_version_id", nullable=True)
    op.alter_column("entitlements", "file_version_id", nullable=True)
    op.create_check_constraint("ready_has_file", "entitlements",
                               "watermark_status <> 'READY' OR file_version_id IS NOT NULL")
    op.create_index("ix_entitlements_awaiting_file", "entitlements", ["product_id"],
                    postgresql_where=sa.text("file_version_id IS NULL"))


def downgrade() -> None:
    # PostgreSQL refuses the downgrade while orders still await a file; preserve paid records.
    op.drop_index("ix_entitlements_awaiting_file", table_name="entitlements")
    op.drop_constraint("ready_has_file", "entitlements", type_="check")
    op.alter_column("entitlements", "file_version_id", nullable=False)
    op.alter_column("order_items", "file_version_id", nullable=False)
