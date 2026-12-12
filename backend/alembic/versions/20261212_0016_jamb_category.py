"""A JAMB-only category for the JAMB menu page, separate from WAEC.

The JAMB page lists only JAMB UTME materials; WAEC and NECO packs keep the existing "JAMB & WAEC" category until
they are moved. Adds the category only where neither the slug nor the name exists yet.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "INSERT INTO categories (id, slug, name, description, status, sort_order, created_at, updated_at) "
        "SELECT gen_random_uuid(), 'jamb', 'JAMB UTME', "
        "'JAMB UTME past questions, subject practice and CBT-style mock tests with worked answers.', 'ACTIVE', 2, now(), now() "
        "WHERE NOT EXISTS (SELECT 1 FROM categories WHERE slug = 'jamb' OR lower(name) = 'jamb utme')"))


def downgrade() -> None:
    op.execute("DELETE FROM categories c WHERE c.slug = 'jamb' "
               "AND NOT EXISTS (SELECT 1 FROM products p WHERE p.category_id = c.id OR c.id = ANY(p.also_category_ids))")
