"""Verify functional indexes that Alembic cannot compare reliably."""

import os

import pytest
from sqlalchemy import create_engine, text


@pytest.mark.parametrize(
    ("table", "index", "expression"),
    [
        ("products", "ix_products_search", "title || ' ' || description"),
        ("jobs", "ix_jobs_search", "title || ' ' || location || ' ' || eligibility"),
        ("pages", "ix_pages_search", "title || ' ' || body"),
    ],
)
def test_search_indexes_are_usable(table, index, expression):
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires migrated PostgreSQL")
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SET LOCAL enable_seqscan = off"))
            # Values come from the fixed test cases above, never user input.
            query = text(
                f"EXPLAIN SELECT id FROM {table} WHERE "  # nosec B608
                f"to_tsvector('english'::regconfig, {expression}) "
                "@@ plainto_tsquery('english', :query)"
            )
            plan = "\n".join(row[0] for row in connection.execute(query, {"query": "nursing"}))
            assert index in plan
    finally:
        engine.dispose()
