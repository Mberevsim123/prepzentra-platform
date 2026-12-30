"""Add an optional staff-managed examination level code.

Revision ID: 0034
Revises: 0033
"""

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("academic_examinations", sa.Column("level_code", sa.String(length=40), nullable=True))
    op.create_check_constraint(
        op.f("ck_academic_examinations_level_code_format"),
        "academic_examinations",
        "level_code IS NULL OR level_code ~ '^[A-Z0-9]+(-[A-Z0-9]+)*$'",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_academic_examinations_level_code_format"), "academic_examinations", type_="check"
    )
    op.drop_column("academic_examinations", "level_code")
