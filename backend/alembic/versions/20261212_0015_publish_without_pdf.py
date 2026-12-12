"""A published material no longer needs a PDF: it can go live first and have its PDF added when ready.

Buying stays closed until a clean PDF is the current file (enforced in the catalogue's `is_sellable` and again at
checkout), so nobody can pay for a material with nothing to download.

Revision ID: 0015
Revises: 0014
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("published_complete", "products", type_="check")
    op.create_check_constraint("published_complete", "products",
                               "status <> 'PUBLISHED' OR published_at IS NOT NULL")


def downgrade() -> None:
    # Unpublish anything live without a PDF first, or the stricter rule cannot be restored.
    op.execute("UPDATE products SET status = 'DRAFT' WHERE status = 'PUBLISHED' AND current_file_id IS NULL")
    op.drop_constraint("published_complete", "products", type_="check")
    op.create_check_constraint("published_complete", "products",
                               "status <> 'PUBLISHED' OR (published_at IS NOT NULL AND current_file_id IS NOT NULL)")
