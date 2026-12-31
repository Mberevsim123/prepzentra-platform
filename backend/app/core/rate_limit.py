"""Fixed-window rate limiting backed by Redis (plan §7.2, §9.1, §15.2)."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable

from fastapi import Request

from app.core.config import settings
from app.core.exceptions import RateLimited
from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)


class LocalWindow:
    """Counters inside this process. They back up Redis, and need no network call for the per-address flood guard."""

    def __init__(self, max_keys: int = 50_000) -> None:
        self._max_keys = max_keys
        self._counts: dict[str, tuple[int, int]] = {}  # key -> (window, count)

    def add(self, key: str, window_seconds: int) -> int:
        window = int(time.time() // window_seconds)
        seen, count = self._counts.get(key, (window, 0))
        count = count + 1 if seen == window else 1
        if key not in self._counts and len(self._counts) >= self._max_keys:
            self._counts.clear()  # memory stays bounded even if an attacker uses endless addresses
        self._counts[key] = (window, count)
        return count

    def clear(self) -> None:
        self._counts.clear()


_fallback = LocalWindow()


def seconds_left(window_seconds: int) -> int:
    return max(window_seconds - int(time.time() % window_seconds), 1)


def client_ip(request: Request) -> str:
    # Prefer the edge proxy's own header when one is configured: X-Forwarded-For can carry values the client
    # sent itself, which would let a caller dodge rate limits by inventing addresses.
    if settings.CLIENT_IP_HEADER:
        value = (request.headers.get(settings.CLIENT_IP_HEADER) or "").split(",")[0].strip()
        if value:
            return value[:64]
    return request.client.host if request.client else "unknown"


async def hit(bucket: str, identity: str, limit: int, window_seconds: int) -> None:
    if not settings.RATE_LIMIT_ENABLED:
        return
    ident = hashlib.sha256(identity.encode()).hexdigest()[:32]
    window = int(time.time() // window_seconds)
    key = f"rl:{bucket}:{ident}:{window}"
    try:
        r = get_redis()
        async with r.pipeline() as pipe:
            pipe.incr(key)
            pipe.expire(key, window_seconds + 1)
            count = (await pipe.execute())[0]
    except Exception as exc:
        # Redis is down: keep limiting with this process's own counters, so an outage never removes the protection
        # against password guessing. Each API process counts separately, so the effective limit is a little higher.
        log.warning("rate_limit_backend_unavailable", bucket=bucket, error=type(exc).__name__)
        count = _fallback.add(f"{bucket}:{ident}", window_seconds)
    if int(count) > limit:
        log.warning("rate_limited", bucket=bucket)
        raise RateLimited(headers={"Retry-After": str(seconds_left(window_seconds))})


def rate_limit(bucket: str, limit: int, window_seconds: int, by: str = "ip") -> Callable:
    """FastAPI dependency factory. `by` = 'ip' or 'user' (falls back to ip if anonymous)."""

    async def dependency(request: Request) -> None:
        identity = client_ip(request)
        if by == "user":
            principal = getattr(request.state, "principal", None)
            if principal is not None:
                identity = f"user:{principal.user.id}"
        await hit(bucket, identity, limit, window_seconds)

    return dependency
