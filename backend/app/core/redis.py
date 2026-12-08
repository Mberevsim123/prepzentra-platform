"""Redis client (rate limiting, temporary coordination only — never authoritative financial state)."""

from __future__ import annotations

import redis

from app.core.config import settings

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
    return _client


def set_redis(client: redis.Redis | None) -> None:
    """Test hook (fakeredis)."""
    global _client
    _client = client
