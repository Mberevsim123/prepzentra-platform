"""Platform-provided database URLs are accepted as-is (Railway, Azure, Cloud SQL hand out postgres:// forms)."""

import base64

import pytest

from app.core.config import Settings


@pytest.mark.parametrize("url", ["postgres://u:p@db:5432/x", "postgresql://u:p@db:5432/x", "postgresql+psycopg://u:p@db:5432/x"])
def test_database_url_gets_the_psycopg_driver(url):
    assert Settings(DATABASE_URL=url).DATABASE_URL == "postgresql+psycopg://u:p@db:5432/x"


def _production(**changed):
    safe = {
        "APP_ENV": "production", "APP_SECRET_KEY": "a" * 40, "SESSION_SECRET": "b" * 40, "EMAIL_WEBHOOK_SECRET": "c" * 40,
        "COOKIE_SECURE": True, "FIELD_ENCRYPTION_KEYS": "k1:" + base64.b64encode(b"x" * 32).decode(), "RATE_LIMIT_ENABLED": True,
        "PAYMENT_PROVIDER": "paystack", "PAYSTACK_SECRET_KEY": "sk_live_" + "x", "STORAGE_BACKEND": "s3", "CLAMAV_HOST": "clamav",
        "EMAIL_PROVIDER": "http", "SMS_PROVIDER": "none", "FRONTEND_BASE_URL": "https://example.ng", "PUBLIC_BASE_URL": "https://example.ng",
        "PAYMENT_CALLBACK_URL": "https://example.ng/checkout/complete",
    }
    return Settings(**(safe | changed))


@pytest.mark.parametrize("name", ["FRONTEND_BASE_URL", "PAYMENT_CALLBACK_URL"])
@pytest.mark.parametrize("url", ["http://localhost:3000", "http://127.0.0.1:3000/x", "example.ng"])
def test_production_refuses_a_website_address_that_leads_nowhere(name, url):
    assert _production().is_production
    with pytest.raises(ValueError, match=name):
        _production(**{name: url})
