"""Audit trail reads. Writes go through service.record (append-only; DB trigger forbids UPDATE/DELETE)."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, select

from app.core.repository import Repository
from app.modules.audit.models import AuditEvent


class AuditRepository(Repository[AuditEvent]):
    model = AuditEvent

    def stmt(self, *, action: str | None, actor_id: uuid.UUID | None, resource_type: str | None,
             resource_id: str | None) -> Select:
        stmt = select(AuditEvent)
        if action:
            # Prefix match with LIKE metacharacters escaped (a '%' in the filter must not widen the search).
            escaped = action.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            stmt = stmt.where(AuditEvent.action.like(f"{escaped}%", escape="\\"))
        if actor_id:
            stmt = stmt.where(AuditEvent.actor_id == actor_id)
        if resource_type:
            stmt = stmt.where(AuditEvent.resource_type == resource_type)
        if resource_id:
            stmt = stmt.where(AuditEvent.resource_id == resource_id)
        return stmt.order_by(AuditEvent.timestamp.desc())
