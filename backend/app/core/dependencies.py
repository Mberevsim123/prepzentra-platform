"""Shared authentication / authorisation dependencies (plan §7.6, §11)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Forbidden, Unauthorized
from app.core.security import constant_time_equals, csrf_token_for
from app.core.time import utcnow
from app.modules.identity.models import Session as UserSession
from app.modules.identity.models import User, UserStatus
from app.modules.identity.permissions import CUSTOMER_PERMISSIONS
from app.modules.identity.service import resolve_session, session_is_live  # noqa: F401  (re-export)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass
class Principal:
    user: User
    session: UserSession
    via: str  # "cookie" | "bearer"
    permissions: frozenset[str] = field(default_factory=frozenset)
    roles: frozenset[str] = field(default_factory=frozenset)

    @property
    def mfa_pending(self) -> bool:
        return self.session.mfa_required and self.session.mfa_verified_at is None

    @property
    def is_privileged(self) -> bool:
        return any(r != "customer" for r in self.roles)

    def has(self, perm: str) -> bool:
        return perm in self.permissions


def _extract_token(request: Request) -> tuple[str | None, str | None]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None, "bearer"
    cookie = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if cookie:
        return cookie, "cookie"
    return None, None


def allowed_origins() -> set[str]:
    return {o.rstrip("/") for o in settings.ALLOWED_ORIGINS} | {settings.PUBLIC_BASE_URL.rstrip("/")}


def check_origin(request: Request) -> None:
    """Origin validation for state-changing browser requests."""
    origin = request.headers.get("origin")
    if not origin:
        referer = request.headers.get("referer")
        if referer:
            parts = urlsplit(referer)
            origin = f"{parts.scheme}://{parts.netloc}"
    if origin and origin.rstrip("/") not in allowed_origins():
        raise Forbidden("Cross-origin request rejected.", code="ORIGIN_REJECTED")


def _check_csrf(request: Request, session: UserSession) -> None:
    check_origin(request)
    supplied = request.headers.get("x-csrf-token", "")
    if not supplied or not constant_time_equals(supplied, csrf_token_for(str(session.id))):
        raise Forbidden("CSRF token missing or invalid.", code="CSRF_FAILED")


def load_permissions(user: User) -> tuple[frozenset[str], frozenset[str]]:
    roles = frozenset(r.name for r in user.roles)
    perms = frozenset(p.code for r in user.roles for p in r.permissions)
    return roles, perms


def get_optional_principal(request: Request, db: Session = Depends(get_db)) -> Principal | None:
    token, via = _extract_token(request)
    if not token or via is None:
        return None
    resolved = resolve_session(db, token)
    if resolved is None:
        return None
    s, user = resolved
    if via == "cookie" and request.method not in SAFE_METHODS:
        _check_csrf(request, s)
    roles, perms = load_permissions(user)
    principal = Principal(user=user, session=s, via=via, permissions=perms, roles=roles)
    request.state.principal = principal
    return principal


def get_principal_allow_mfa_pending(principal: Principal | None = Depends(get_optional_principal)) -> Principal:
    if principal is None:
        raise Unauthorized()
    return principal


def require_principal(principal: Principal = Depends(get_principal_allow_mfa_pending)) -> Principal:
    if principal.mfa_pending:
        raise Unauthorized("Multifactor verification required.", code="MFA_REQUIRED")
    return principal


def require_active_verified(principal: Principal = Depends(require_principal)) -> Principal:
    """Customer financial guard: verified + active account (plan §11.1)."""
    if principal.user.status != UserStatus.ACTIVE or principal.user.verified_at is None:
        raise Forbidden("A verified, active account is required.", code="ACCOUNT_NOT_VERIFIED")
    return principal


def require_permission(*perms: str):
    def dependency(principal: Principal = Depends(require_principal)) -> Principal:
        missing = [p for p in perms if not principal.has(p)]
        if missing:
            raise Forbidden()
        privileged = any(p not in CUSTOMER_PERMISSIONS for p in perms)
        if privileged and principal.session.mfa_verified_at is None:
            raise Forbidden(
                "Multifactor authentication is required for privileged operations.", code="MFA_ENROLLMENT_REQUIRED"
            )
        return principal

    return dependency


def require_step_up(principal: Principal = Depends(require_principal)) -> Principal:
    s = principal.session
    window = timedelta(minutes=settings.STEP_UP_WINDOW_MINUTES)
    if s.step_up_at is None or s.step_up_at + window < utcnow():
        raise Forbidden("Re-authenticate with your MFA code to continue.", code="STEP_UP_REQUIRED")
    return principal
