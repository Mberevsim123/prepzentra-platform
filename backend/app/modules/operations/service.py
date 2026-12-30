"""Health, consent, support and data-subject rights (NDPA — plan §18.4)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequest, Conflict, NotFound
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.schemas import PageParams
from app.modules.audit import service as audit
from app.modules.operations.models import ConsentRecord, SupportRequest
from app.modules.operations.repository import ConsentRepository, SupportRepository

log = get_logger(__name__)


# ------------------------------------------------------------------------------------------ health
async def readiness(db: AsyncSession) -> dict[str, Any]:
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # pragma: no cover - exercised in failure-injection tests via monkeypatch
        log.error("readiness_db_failed", error=type(exc).__name__)
        checks["database"] = "unavailable"
    try:
        await get_redis().ping()
        checks["redis"] = "ok"
    except Exception as exc:
        log.error("readiness_redis_failed", error=type(exc).__name__)
        checks["redis"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    return {"status": "ready" if ok else "not_ready", "checks": checks}


# ------------------------------------------------------------------------------------------ consent
def record_consent(db: AsyncSession, *, user_id: uuid.UUID, purpose: str, granted: bool, ip: str | None) -> ConsentRecord:
    return ConsentRepository(db).add(ConsentRecord(user_id=user_id, purpose=purpose, granted=granted, ip_address=ip))


async def latest_consents(db: AsyncSession, user_id: uuid.UUID) -> dict[str, bool]:
    return {r.purpose: r.granted for r in await ConsentRepository(db).latest(user_id)}


async def set_consent(db: AsyncSession, user_id: uuid.UUID, purpose: str, granted: bool, ip: str | None) -> dict[str, bool]:
    record_consent(db, user_id=user_id, purpose=purpose, granted=granted, ip=ip)
    audit.record(db, action="privacy.consent", actor_id=user_id, details={"purpose": purpose, "granted": granted})
    await db.commit()
    return await latest_consents(db, user_id)


# ------------------------------------------------------------------------------------------ support
async def create_support_request(db: AsyncSession, user_id: uuid.UUID, data: dict[str, Any]) -> SupportRequest:
    from app.modules.commerce import service as commerce

    if data.get("order_id") is not None:
        # The order must be the requester's own: otherwise a customer could attach (and get staff to act on)
        # someone else's order. Same 404 either way — no existence leak.
        await commerce.get_owned_order(db, user_id, data["order_id"])
    req = await SupportRepository(db).add_and_flush(SupportRequest(user_id=user_id, **data))
    audit.record(db, action="support.request_created", actor_id=user_id, resource_type="support_request",
                 resource_id=req.id)
    await db.commit()
    return req


async def my_support_requests(db: AsyncSession, user_id: uuid.UUID) -> list[SupportRequest]:
    return await SupportRepository(db).recent_for_user(user_id)


async def list_support_requests(db: AsyncSession, params: PageParams, status: str | None, **filters: Any) -> dict[str, Any]:
    repo = SupportRepository(db)
    return await repo.page(repo.admin_stmt(status=status, **filters), params)


async def get_support_request(db: AsyncSession, request_id: uuid.UUID) -> SupportRequest:
    req = await SupportRepository(db).get(request_id)
    if req is None:
        raise NotFound("Support request not found.")
    return req


async def assign_support_request(db: AsyncSession, actor_id: uuid.UUID, request_id: uuid.UUID,
                           assignee_id: uuid.UUID) -> SupportRequest:
    from app.modules.identity import service as identity

    if not await identity.user_has_permission(db, assignee_id, "support.manage"):
        raise Conflict("The assignee must be an active member of support staff.", code="INVALID_ASSIGNEE")
    req = await SupportRepository(db).get_for_update(request_id)
    if req is None:
        raise NotFound("Support request not found.")
    req.assigned_to = assignee_id
    if req.status == "OPEN":
        req.status = "IN_PROGRESS"
    audit.record(db, action="support.request_assigned", actor_id=actor_id, resource_type="support_request",
                 resource_id=req.id, details={"assignee_id": str(assignee_id)})
    await db.commit()
    return req


async def open_support_count(db: AsyncSession) -> int:
    return await SupportRepository(db).open_count()


async def update_support_request(db: AsyncSession, actor_id: uuid.UUID, request_id: uuid.UUID, status: str,
                           resolution: str | None) -> SupportRequest:
    req = await SupportRepository(db).get_for_update(request_id)
    if req is None:
        raise NotFound("Support request not found.")
    req.status = status
    req.resolution = resolution
    req.assigned_to = actor_id
    audit.record(db, action="support.request_updated", actor_id=actor_id, resource_type="support_request",
                 resource_id=req.id, details={"status": status})
    await db.commit()
    return req


# ------------------------------------------------------------------------------------------ data-subject rights
def _rows(items: list[Any], *cols: str) -> list[dict[str, Any]]:
    return [{c: (str(getattr(r, c)) if getattr(r, c) is not None else None) for c in cols} for r in items]


async def data_export(db: AsyncSession, user_id: uuid.UUID, actor_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Machine-readable copy of the personal data held about the user (data access / portability right).
    Each module exposes its own export query; this function only composes them."""
    from app.modules.commerce import service as commerce
    from app.modules.fulfilment import service as fulfilment
    from app.modules.identity import service as identity
    from app.modules.payments import service as payments
    from app.modules.practice import service as practice
    from app.modules.receipts import service as receipts
    from app.modules.subscriptions import access as subscriptions

    u = await identity.get_user(db, user_id)
    out = {
        "profile": {"id": str(u.id), "email": u.email, "full_name": u.full_name, "phone": u.phone,
                    "region": u.region, "state_of_origin": u.state_of_origin, "status": u.status,
                    "created_at": u.created_at.isoformat(),
                    "verified_at": u.verified_at.isoformat() if u.verified_at else None},
        "orders": _rows(await commerce.orders_for_export(db, user_id), "id", "order_reference", "status", "total_kobo",
                        "currency", "created_at", "paid_at"),
        "payments": _rows(await payments.payments_for_export(db, user_id), "id", "short_ref", "reference", "status", "amount_kobo",
                          "paid_at"),
        "receipts": _rows(await receipts.receipts_for_export(db, user_id), "id", "receipt_number", "amount_kobo",
                          "issued_at"),
        "entitlements": _rows(await fulfilment.entitlements_for_export(db, user_id), "id", "product_id", "status",
                              "used_count", "download_limit", "created_at"),
        "exam_subscriptions": _rows(await subscriptions.subscriptions_for_export(db, user_id), "id", "plan_id", "status",
                                    "starts_at", "ends_at", "created_at"),
        "exam_practice": await practice.export_for(db, user_id),
        "consents": _rows(await ConsentRepository(db).history(user_id), "purpose", "granted", "policy_version",
                          "created_at"),
        "support_requests": _rows(await SupportRepository(db).recent_for_user(user_id, limit=1000), "id", "category",
                                  "subject", "status", "created_at"),
    }
    # Staff-fulfilled requests (actor ≠ subject) are recorded as such for the DSAR register.
    audit.record(db, action="privacy.data_export" if actor_id in (None, user_id) else "privacy.data_export_by_staff",
                 actor_id=actor_id or user_id, resource_type="user", resource_id=user_id)
    await db.commit()
    return out


async def request_deletion(db: AsyncSession, user_id: uuid.UUID, confirm: bool, reason: str | None) -> SupportRequest:
    """Records an erasure request. Financial records are retained as legally required; the privacy team
    processes the remainder (anonymisation) through the support workflow."""
    if not confirm:
        raise BadRequest("Please confirm the deletion request.", code="CONFIRMATION_REQUIRED")
    req = await SupportRepository(db).add_and_flush(SupportRequest(
        user_id=user_id, category="data_request", subject="Account deletion request",
        message=reason or "User requested deletion of personal data."))
    audit.record(db, action="privacy.deletion_requested", actor_id=user_id, resource_type="support_request",
                 resource_id=req.id)
    await db.commit()
    return req


async def erase_account(db: AsyncSession, actor: Any, user_id: uuid.UUID, reason: str,
                  support_request_id: uuid.UUID | None) -> dict[str, Any]:
    """Fulfil an erasure request across modules in ONE transaction: identity tombstone, e-mail delivery log, support
    free text. Orders, payments, receipts and their buyer snapshots are retained as statutory financial records."""
    from app.modules.identity import service as identity
    from app.modules.notifications import service as notifications
    from app.modules.practice import service as practice

    await identity.anonymise_user(db, actor, user_id, reason)
    erased = {"notifications": await notifications.erase_user(db, user_id),
              "practice_sessions": await practice.erase_user(db, user_id),
              "support_requests": await SupportRepository(db).erase_for_user(user_id)}
    if support_request_id is not None:
        req = await SupportRepository(db).get_for_update(support_request_id)
        if req is not None and req.category == "data_request":
            req.status, req.resolution, req.assigned_to = "RESOLVED", "Account erased.", actor.id
    audit.record(db, action="privacy.erasure_completed", actor_id=actor.id, resource_type="user", resource_id=user_id,
                 details=erased)
    await db.commit()
    return {"user_id": str(user_id), "status": "DELETED", "erased": erased,
            "retained": ["orders", "payments", "refunds", "receipts", "audit_events", "consent_records"]}
