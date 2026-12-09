from __future__ import annotations

import hashlib
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact
from app.core.request_context import get_correlation_id
from app.modules.audit.models import AuditEvent
from app.modules.audit.repository import AuditRepository


def record(
    db: AsyncSession,
    *,
    action: str,
    outcome: str = "SUCCESS",
    actor_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: Any = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditEvent:
    """Adds an audit row to the caller's transaction (committed with the business change)."""
    ev = AuditEvent(
        actor_id=actor_id,
        action=action,
        outcome=outcome,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        correlation_id=get_correlation_id(),
        details=redact(details) if details else None,
        ip_address=ip_address,
    )
    db.add(ev)
    return ev


def key_fingerprint(key: str) -> str:
    """Redacted idempotency-key fingerprint for financial audit records (plan §17.4)."""
    return hashlib.sha256(key.encode()).hexdigest()[:12]


async def list_events(db: AsyncSession, params: Any, *, action: str | None, actor_id: uuid.UUID | None,
                resource_type: str | None, resource_id: str | None) -> dict[str, Any]:
    repo = AuditRepository(db)
    return await repo.page(repo.stmt(action=action, actor_id=actor_id, resource_type=resource_type,
                               resource_id=resource_id), params)
