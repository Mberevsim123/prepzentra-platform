"""The super admin may approve a refund they requested (owner's decision, 2026-12-31).

Revision ID: 0050
Revises: 0049
"""

import sqlalchemy as sa
from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

NAME = "ck_refunds_maker_checker"


def upgrade() -> None:
    op.add_column("refunds", sa.Column("owner_approved", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.drop_constraint(op.f(NAME), "refunds", type_="check")
    op.create_check_constraint(op.f(NAME), "refunds",
                               "approved_by IS NULL OR approved_by <> requested_by OR auto_approved OR owner_approved")


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "refunds", type_="check")
    # Keep the owner's past approvals valid under the older rule, which knows only this flag.
    op.execute("UPDATE refunds SET auto_approved = true WHERE owner_approved AND approved_by = requested_by")
    op.create_check_constraint(op.f(NAME), "refunds",
                               "approved_by IS NULL OR approved_by <> requested_by OR auto_approved")
    op.drop_column("refunds", "owner_approved")
