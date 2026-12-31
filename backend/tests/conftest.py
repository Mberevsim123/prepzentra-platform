from __future__ import annotations

import os
import tempfile

# ---- test configuration must be applied before the application is imported ----
_STORAGE = tempfile.mkdtemp(prefix="pz-storage-")
os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": os.environ.get(
            "TEST_DATABASE_URL", "postgresql+psycopg://prepzendra:prepzendra@localhost:5432/prepzendra_test"
        ),
        "EMAIL_PROVIDER": "memory",
        "PAYMENT_PROVIDER": "fake",
        "PAYSTACK_SECRET_KEY": "sk_test_prepzendra_webhook_secret",
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_PATH": _STORAGE,
        "COOKIE_SECURE": "false",
        "ALLOWED_ORIGINS": "http://testserver,http://localhost:3000",
        "PUBLIC_BASE_URL": "http://testserver",
        "LOG_JSON": "true",
        "LOG_LEVEL": "WARNING",
        "ARGON2_TIME_COST": "1",
        "ARGON2_MEMORY_COST_KIB": "8192",
        "ARGON2_PARALLELISM": "1",
        "DB_POOL_SIZE": "20",
        "PDF_ISOLATION": "inline",
        "FILE_SCAN_INLINE_SECONDS": "0",  # existing tests drive the worker path; inline scanning has its own tests
        "DB_MAX_OVERFLOW": "20",
        "DB_NULL_POOL": "true",
    }
)

import pytest  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import engine as async_engine  # noqa: E402
from app.core.redis import set_redis  # noqa: E402
from app.integrations.email.provider import MemoryEmailProvider, set_email_provider  # noqa: E402
from app.integrations.sms.provider import MemorySmsProvider, set_sms_provider  # noqa: E402
from tests.db import SessionLocal, run, sync_engine  # noqa: E402
from tests.fake_redis import LoopSafeRedis  # noqa: E402

KEEP_TABLES = {"roles", "permissions", "role_permissions", "alembic_version", "agents", "agent_controls"}


@pytest.fixture(scope="session", autouse=True)
def _database():
    with sync_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.attributes["database_url"] = settings.DATABASE_URL
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")
    yield
    sync_engine.dispose()
    run(async_engine.dispose())


def _truncate() -> None:
    with sync_engine.begin() as conn:
        tables = [r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))]
        victims = [t for t in tables if t not in KEEP_TABLES]
        if victims:
            conn.execute(text(f"TRUNCATE {', '.join(victims)} RESTART IDENTITY CASCADE"))
        seqs = [r[0] for r in conn.execute(text("SELECT sequence_name FROM information_schema.sequences "
                                                "WHERE sequence_schema='public'"))]
        for s in seqs:
            conn.execute(text(f"ALTER SEQUENCE {s} RESTART WITH 1"))


@pytest.fixture(autouse=True)
def _clean_state():
    _truncate()
    set_redis(LoopSafeRedis())  # type: ignore[arg-type]
    mail = MemoryEmailProvider()
    set_email_provider(mail)
    set_sms_provider(MemorySmsProvider())
    from tests import helpers

    helpers.reset_integrations()
    yield


@pytest.fixture
def sms() -> MemorySmsProvider:
    from app.integrations.sms.provider import get_sms_provider

    return get_sms_provider()  # type: ignore[return-value]


@pytest.fixture
def mail() -> MemoryEmailProvider:
    from app.integrations.email.provider import get_email_provider

    return get_email_provider()  # type: ignore[return-value]


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.rollback()
    s.close()


@pytest.fixture
def client():
    from app.main import app

    # One event loop (the client's portal) for every request of the test.
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture
def anon(client):
    return client
