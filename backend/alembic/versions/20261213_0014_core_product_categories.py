"""Core product categories the homepage tiles and category pages rely on.

/nursing, /aptitude-tests, /jamb and /civil-service list materials by these slugs, and the homepage counts them.
They were created by hand in development; this adds them in every environment so production shows the same
structure. Adds only where neither the slug nor the name exists yet, so editors' own categories are never touched.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

CATEGORIES = [
    ("school-of-nursing", "School of Nursing", "Entrance examination past questions and practice for schools of nursing and midwifery."),
    ("job-aptitude-tests", "Job aptitude tests", "Recruitment aptitude tests: numerical, verbal and abstract reasoning in current CBT formats."),
    ("jamb-waec", "JAMB & WAEC", "UTME and SSCE past questions with worked answers."),
    ("civil-service", "Civil service", "Federal and state civil service, paramilitary and agency recruitment exams."),
]


def upgrade() -> None:
    conn = op.get_bind()
    for order, (slug, name, description) in enumerate(CATEGORIES):
        conn.execute(sa.text(
            "INSERT INTO categories (id, slug, name, description, status, sort_order, created_at, updated_at) "
            "SELECT gen_random_uuid(), CAST(:slug AS varchar), CAST(:name AS varchar), CAST(:description AS text), "
            "'ACTIVE', :order, now(), now() "
            "WHERE NOT EXISTS (SELECT 1 FROM categories WHERE slug = CAST(:slug AS varchar) "
            "OR lower(name) = lower(CAST(:name AS varchar)))"),
            {"slug": slug, "name": name, "description": description, "order": order})


def downgrade() -> None:
    conn = op.get_bind()
    for slug, _, _ in CATEGORIES:  # only categories no material uses
        conn.execute(sa.text(
            "DELETE FROM categories c WHERE c.slug = :slug "
            "AND NOT EXISTS (SELECT 1 FROM products p WHERE p.category_id = c.id OR c.id = ANY(p.also_category_ids))"),
            {"slug": slug})
