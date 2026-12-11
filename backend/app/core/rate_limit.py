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
    except Exception as exc:  # fail open on Redis outage, but log for alerting
        log.warning("rate_limit_backend_unavailable", bucket=bucket, error=type(exc).__name__)
        return
    if int(count) > limit:
        retry_after = window_seconds - int(time.time() % window_seconds)
        log.warning("rate_limited", bucket=bucket)
        raise RateLimited(headers={"Retry-After": str(max(retry_after, 1))})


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
