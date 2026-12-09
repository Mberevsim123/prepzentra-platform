"""Financial endpoint guards (plan §11). Shared FastAPI dependencies enforce the common controls; domain
policies in the services enforce operation-specific restrictions (ownership, maker-checker, limits)."""

from __future__ import annotations

from fastapi import Depends

from app.core.dependencies import (
    Principal,
    require_active_verified,
    require_permission,
    require_step_up,
)
from app.core.exceptions import Forbidden
from app.core.rate_limit import hit


def customer_financial(permission: str, bucket: str = "financial", limit: int = 30, window: int = 60):
    """Authenticated + verified + active + permission + rate limit. CSRF is enforced by the session dependency
    for cookie-authenticated requests; ownership is enforced in services; idempotency by the route."""

    async def dependency(principal: Principal = Depends(require_active_verified)) -> Principal:
        if not principal.has(permission):
            raise Forbidden()
        await hit(bucket, f"user:{principal.user.id}", limit, window)
        return principal

    return dependency


def staff_financial(*permissions: str, step_up: bool = True):
    """Explicit financial permission + MFA-verified session + (optional) recent step-up authentication."""

    async def dependency(principal: Principal = Depends(require_permission(*permissions))) -> Principal:
        if step_up:
            await require_step_up(principal)
        await hit("staff_financial", f"user:{principal.user.id}", 60, 60)
        return principal

    return dependency
