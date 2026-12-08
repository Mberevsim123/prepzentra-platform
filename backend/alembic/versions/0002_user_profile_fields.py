"""Add optional user profile fields.

Revision ID: 0002_user_profile_fields
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_user_profile_fields"
down_revision = "0001_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("phone_number", sa.String(32), nullable=True))
    op.add_column("users", sa.Column("region", sa.String(128), nullable=True))
    op.add_column("users", sa.Column("state_of_origin", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "state_of_origin")
    op.drop_column("users", "region")
    op.drop_column("users", "phone_number")
