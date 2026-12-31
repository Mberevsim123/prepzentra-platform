"""Sensitive data is encrypted before it leaves the process or on the connection that carries it."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import Settings, settings
from app.core.redis import get_redis
from app.modules.agents import live
from app.modules.agents.context import WorkingMemory
from tests.db import run
from tests.unit.test_config_urls import _production


@pytest.mark.parametrize("env,url,mode", [
    ("development", "postgresql://u:p@db/x", None), ("staging", "postgresql://u:p@db/x", "require"),
    ("staging", "postgresql://u:p@db/x?sslmode=disable", None)])
def test_database_connection_must_be_encrypted_outside_development(monkeypatch, env, url, mode):
    s = Settings(DATABASE_URL=url)
    monkeypatch.setattr(s, "APP_ENV", env)
    assert s.database_connect_args.get("sslmode") == mode


def test_stricter_database_mode_can_be_chosen():
    assert _production(DB_SSLMODE="verify-full").database_connect_args == {"sslmode": "verify-full"}
    assert _production().database_connect_args == {"sslmode": "require"}


@pytest.mark.parametrize("name", ["PUBLIC_BASE_URL", "FRONTEND_BASE_URL", "STORAGE_ENDPOINT", "EMAIL_API_URL", "PAYSTACK_BASE_URL"])
def test_production_refuses_unencrypted_addresses(name):
    with pytest.raises(ValueError, match=name):
        _production(**{name: "http://example.ng"})


def test_redis_holds_only_ciphertext(client):
    task, secret = uuid.uuid4(), "Your order PZ-12345 was paid"

    async def scenario():
        await live.publish(task, "text", text=secret)
        memory = WorkingMemory(task)
        await memory.put("finding", secret)
        stored = str(await get_redis().xrange(live.key(task))) + str(await get_redis().hgetall(memory.key))
        await get_redis().hset(memory.key, "old", "written before encryption")
        return stored, await live.read(task, "0", 0), await memory.all()

    stored, events, notes = run(scenario())
    assert secret not in stored and stored.count("enc:") == 2
    assert events[0][1] == {"type": "text", "text": secret}
    assert notes == {"finding": secret}


def test_field_encryption_is_aes_256():
    from app.core.security import _keyring

    assert settings.is_production is False
    assert all(len(k) == 32 for k in _keyring()[1].values())
