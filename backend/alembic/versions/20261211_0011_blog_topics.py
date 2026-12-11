"""Blog topics: the job categories the public Blog groups posts by.

Adds them only where neither the slug nor the name exists yet, so editors' own categories are never touched.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TOPICS = [
    ("job-updates", "Job updates"),
    ("civil-service", "Civil service"),
    ("graduate-trainee", "Graduate trainee"),
    ("health-nursing", "Health & nursing"),
    ("admissions-scholarships", "Admissions & scholarships"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for slug, name in TOPICS:
        conn.execute(sa.text(
            "INSERT INTO job_categories (id, slug, name) SELECT gen_random_uuid(), CAST(:slug AS varchar), CAST(:name AS varchar) "
            "WHERE NOT EXISTS (SELECT 1 FROM job_categories WHERE slug = CAST(:slug AS varchar) OR lower(name) = lower(CAST(:name AS varchar)))"),
            {"slug": slug, "name": name})


def downgrade() -> None:
    conn = op.get_bind()
    for slug, _ in TOPICS:  # only topics no post uses
        conn.execute(sa.text("DELETE FROM job_categories c WHERE c.slug = :slug "
                             "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.job_category_id = c.id)"), {"slug": slug})
