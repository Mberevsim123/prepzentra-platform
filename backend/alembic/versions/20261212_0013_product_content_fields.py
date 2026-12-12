"""Study-pack editor: product type, highlights, exam overview, FAQ, tags, extra categories and SEO fields.

All columns are additive with safe defaults, so existing products keep working unchanged.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

PRODUCT_TYPES = ("study_pack", "past_questions", "practice_test", "study_guide", "bundle")


def upgrade() -> None:
    add = lambda *a, **k: op.add_column("products", sa.Column(*a, **k))  # noqa: E731
    add("product_type", sa.String(24), nullable=False, server_default="study_pack")
    add("highlights", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb"))
    add("exam_overview", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb"))
    add("faqs", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb"))
    add("tags", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb"))
    add("also_category_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), nullable=False,
        server_default=sa.text("'{}'::uuid[]"))
    add("job_level", sa.String(40))
    add("requirements", sa.String(300))
    add("seo_title", sa.String(70))
    add("meta_description", sa.String(170))
    add("focus_keyword", sa.String(80))
    add("canonical_url", sa.String(500))
    add("noindex", sa.Boolean(), nullable=False, server_default=sa.false())
    op.create_check_constraint(op.f("ck_products_product_type_valid"), "products",
                               "product_type IN (" + ", ".join(f"'{t}'" for t in PRODUCT_TYPES) + ")")
    op.create_index(op.f("ix_products_also_category_ids"), "products", ["also_category_ids"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index(op.f("ix_products_also_category_ids"), table_name="products")
    op.drop_constraint(op.f("ck_products_product_type_valid"), "products", type_="check")
    for c in ("noindex", "canonical_url", "focus_keyword", "meta_description", "seo_title", "requirements",
              "job_level", "also_category_ids", "tags", "faqs", "exam_overview", "highlights", "product_type"):
        op.drop_column("products", c)
