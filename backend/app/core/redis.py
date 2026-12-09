"""Redis client (rate limiting, temporary coordination only — never authoritative financial state).

Uses redis-py's asyncio client so a slow Redis never blocks the event loop.
"""

from __future__ import annotations

from redis.asyncio import Redis

from app.core.config import settings

_client: Redis | None = None


def get_redis() -> Redis:
    """Return the shared client (creating it is local: the connection pool connects lazily on first command)."""
    global _client
    if _client is None:
        _client = Redis.from_url(settings.REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
    return _client


def set_redis(client: Redis | None) -> None:
    """Test hook (fakeredis.FakeAsyncRedis)."""
    global _client
    _client = client


async def close_redis() -> None:
    """Close the shared client (its pooled connections belong to the event loop that opened them)."""
    global _client
    if _client is not None:
        client, _client = _client, None
        await client.aclose()
