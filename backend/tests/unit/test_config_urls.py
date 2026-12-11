"""Platform-provided database URLs are accepted as-is (Railway, Azure, Cloud SQL hand out postgres:// forms)."""

import pytest

from app.core.config import Settings


@pytest.mark.parametrize("url", ["postgres://u:p@db:5432/x", "postgresql://u:p@db:5432/x", "postgresql+psycopg://u:p@db:5432/x"])
def test_database_url_gets_the_psycopg_driver(url):
    assert Settings(DATABASE_URL=url).DATABASE_URL == "postgresql+psycopg://u:p@db:5432/x"
