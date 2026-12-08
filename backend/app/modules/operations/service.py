"""Health, consent, support and data-subject rights (NDPA — plan §18.4)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.exceptions import BadRequest, NotFound
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.schemas import PageParams
from app.modules.audit import service as audit
from app.modules.operations.models import ConsentRecord, SupportRequest
from app.modules.operations.repository import ConsentRepository, SupportRepository

log = get_logger(__name__)


# ------------------------------------------------------------------------------------------ health
def readiness(db: Session) -> dict[str, Any]:
    checks: dict[str, str] = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:  # pragma: no cover - exercised in failure-injection tests via monkeypatch
        log.error("readiness_db_failed", error=type(exc).__name__)
        checks["database"] = "unavailable"
    try:
        get_redis().ping()
        checks["redis"] = "ok"
    except Exception as exc:
        log.error("readiness_redis_failed", error=type(exc).__name__)
        checks["redis"] = "unavailable"
    ok = all(v == "ok" for v in checks.values())
    return {"status": "ready" if ok else "not_ready", "checks": checks}


# ------------------------------------------------------------------------------------------ consent
def record_consent(db: Session, *, user_id: uuid.UUID, purpose: str, granted: bool, ip: str | None) -> ConsentRecord:
    return ConsentRepository(db).add(ConsentRecord(user_id=user_id, purpose=purpose, granted=granted, ip_address=ip))


def latest_consents(db: Session, user_id: uuid.UUID) -> dict[str, bool]:
    return {r.purpose: r.granted for r in ConsentRepository(db).latest(user_id)}


def set_consent(db: Session, user_id: uuid.UUID, purpose: str, granted: bool, ip: str | None) -> dict[str, bool]:
    record_consent(db, user_id=user_id, purpose=purpose, granted=granted, ip=ip)
    audit.record(db, action="privacy.consent", actor_id=user_id, details={"purpose": purpose, "granted": granted})
    db.commit()
    return latest_consents(db, user_id)


# ------------------------------------------------------------------------------------------ support
def create_support_request(db: Session, user_id: uuid.UUID, data: dict[str, Any]) -> SupportRequest:
    from app.modules.commerce import service as commerce

    if data.get("order_id") is not None:
        # The order must be the requester's own: otherwise a customer could attach (and get staff to act on)
        # someone else's order. Same 404 either way — no existence leak.
        commerce.get_owned_order(db, user_id, data["order_id"])
    req = SupportRepository(db).add_and_flush(SupportRequest(user_id=user_id, **data))
    audit.record(db, action="support.request_created", actor_id=user_id, resource_type="support_request",
                 resource_id=req.id)
    db.commit()
    return req


def my_support_requests(db: Session, user_id: uuid.UUID) -> list[SupportRequest]:
    return SupportRepository(db).recent_for_user(user_id)


def list_support_requests(db: Session, params: PageParams, status: str | None) -> dict[str, Any]:
    repo = SupportRepository(db)
    return repo.page(repo.admin_stmt(status), params)


def update_support_request(db: Session, actor_id: uuid.UUID, request_id: uuid.UUID, status: str,
                           resolution: str | None) -> SupportRequest:
    req = SupportRepository(db).get_for_update(request_id)
    if req is None:
        raise NotFound("Support request not found.")
    req.status = status
    req.resolution = resolution
    req.assigned_to = actor_id
    audit.record(db, action="support.request_updated", actor_id=actor_id, resource_type="support_request",
                 resource_id=req.id, details={"status": status})
    db.commit()
    return req


# ------------------------------------------------------------------------------------------ data-subject rights
def _rows(items: list[Any], *cols: str) -> list[dict[str, Any]]:
    return [{c: (str(getattr(r, c)) if getattr(r, c) is not None else None) for c in cols} for r in items]


def data_export(db: Session, user_id: uuid.UUID) -> dict[str, Any]:
    """Machine-readable copy of the personal data held about the user (data access / portability right).
    Each module exposes its own export query; this function only composes them."""
    from app.modules.commerce import service as commerce
    from app.modules.fulfilment import service as fulfilment
    from app.modules.identity import service as identity
    from app.modules.payments import service as payments
    from app.modules.receipts import service as receipts

    u = identity.get_user(db, user_id)
    out = {
        "profile": {"id": str(u.id), "email": u.email, "full_name": u.full_name, "phone": u.phone,
                    "region": u.region, "state_of_origin": u.state_of_origin, "status": u.status,
                    "created_at": u.created_at.isoformat(),
                    "verified_at": u.verified_at.isoformat() if u.verified_at else None},
        "orders": _rows(commerce.orders_for_export(db, user_id), "id", "order_reference", "status", "total_kobo",
                        "currency", "created_at", "paid_at"),
        "payments": _rows(payments.payments_for_export(db, user_id), "id", "reference", "status", "amount_kobo",
                          "paid_at"),
        "receipts": _rows(receipts.receipts_for_export(db, user_id), "id", "receipt_number", "amount_kobo",
                          "issued_at"),
        "entitlements": _rows(fulfilment.entitlements_for_export(db, user_id), "id", "product_id", "status",
                              "used_count", "download_limit", "created_at"),
        "consents": _rows(ConsentRepository(db).history(user_id), "purpose", "granted", "policy_version",
                          "created_at"),
        "support_requests": _rows(SupportRepository(db).recent_for_user(user_id, limit=1000), "id", "category",
                                  "subject", "status", "created_at"),
    }
    audit.record(db, action="privacy.data_export", actor_id=user_id)
    db.commit()
    return out


def request_deletion(db: Session, user_id: uuid.UUID, confirm: bool, reason: str | None) -> SupportRequest:
    """Records an erasure request. Financial records are retained as legally required; the privacy team
    processes the remainder (anonymisation) through the support workflow."""
    if not confirm:
        raise BadRequest("Please confirm the deletion request.", code="CONFIRMATION_REQUIRED")
    req = SupportRepository(db).add_and_flush(SupportRequest(
        user_id=user_id, category="data_request", subject="Account deletion request",
        message=reason or "User requested deletion of personal data."))
    audit.record(db, action="privacy.deletion_requested", actor_id=user_id, resource_type="support_request",
                 resource_id=req.id)
    db.commit()
    return req
