"""Payment processing, verification, reconciliation and refunds (plan §10, §12).

Locking order is always Order → Payment → Refund to avoid deadlocks. Row locks are never held while the
payment provider is being called: the state is committed first (INITIALISING / PROCESSING), the network call is
made, and the result is applied in a new transaction.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppError, Conflict, Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.core.schemas import PageParams
from app.core.time import utcnow
from app.events.outbox import emit
from app.integrations.payment.provider import (
    ProviderError,
    ProviderNotFound,
    ProviderTimeout,
    TransactionInfo,
    get_payment_provider,
)
from app.modules.audit import service as audit
from app.modules.commerce import service as commerce
from app.modules.commerce.models import OrderStatus
from app.modules.payments.models import (
    ACTIVE_PAYMENT_STATES,
    PAYMENT_TRANSITIONS,
    SETTLED_PAYMENT_STATES,
    Payment,
    PaymentStatus,
    ReconciliationCase,
    Refund,
    RefundStatus,
)
from app.modules.payments.repository import (
    CaseRepository,
    PaymentRepository,
    RefundRepository,
    WebhookEventRepository,
)

log = get_logger(__name__)


class PaymentGatewayError(AppError):
    status_code = 502
    code = "PAYMENT_PROVIDER_ERROR"
    message = "The payment provider rejected the request."


def transition_payment(p: Payment, new_status: str) -> None:
    if p.status == new_status and new_status in (PaymentStatus.UNKNOWN, PaymentStatus.PENDING):
        return
    if new_status not in PAYMENT_TRANSITIONS.get(p.status, set()):
        raise Conflict(f"Payment cannot move from {p.status} to {new_status}.", code="INVALID_PAYMENT_TRANSITION")
    p.status = new_status


async def _payment_reference(db: AsyncSession) -> str:
    """Exactly 8 random digits (e.g. 58392017): the payment ID people see, also sent to Paystack as the reference.
    Unique against both the short IDs and every reference ever sent to Paystack (older ones were longer)."""
    from app.core.formatting import digits

    for _ in range(12):
        ref = digits(8)
        taken = await db.scalar(select(Payment.id).where((Payment.short_ref == ref) | (Payment.reference == ref)))
        if not taken:
            return ref
    raise Conflict("Please try again.", code="REFERENCE_UNAVAILABLE")


def _is_our_reference(reference: str) -> bool:
    """References this platform sends to Paystack: 8 digits now, PZP-… before short IDs were introduced."""
    return reference.startswith("PZP-") or (len(reference) == 8 and reference.isdigit())


def payment_out(p: Payment) -> dict[str, Any]:
    return {
        "id": str(p.id), "order_id": str(p.order_id), "reference": p.reference, "short_ref": p.short_ref,
        "status": p.status,
        "amount_kobo": p.amount_kobo, "currency": p.currency, "attempt_number": p.attempt_number,
        "authorization_url": p.authorization_url if p.status == PaymentStatus.PENDING else None,
        "access_code": p.access_code if p.status == PaymentStatus.PENDING else None,
        "refunded_kobo": p.refunded_kobo, "paid_at": p.paid_at.isoformat() if p.paid_at else None,
        "verified_at": p.verified_at.isoformat() if p.verified_at else None,
        "failure_reason": p.failure_reason,
    }


async def has_active_payment(db: AsyncSession, order_id: uuid.UUID) -> bool:
    """Used by commerce before cancelling/expiring an order (an in-flight charge may still settle)."""
    return await PaymentRepository(db).active_for_order(order_id) is not None


async def get_visible_payment(db: AsyncSession, principal: Any, payment_id: uuid.UUID, *, refresh: bool) -> dict[str, Any]:
    p = await PaymentRepository(db).get(payment_id)
    if p is None or (p.user_id != principal.user.id and not principal.has("payments.read_all")):
        raise NotFound("Payment not found.")  # no existence leak across accounts
    if refresh and p.user_id == principal.user.id and p.status in (PaymentStatus.PENDING, PaymentStatus.UNKNOWN):
        # Server-to-server verification after the browser returns from checkout. The redirect itself proves nothing.
        await reconcile_payment(db, p.id)
        await db.refresh(p)
    return payment_out(p)


async def list_my_payments(db: AsyncSession, user_id: uuid.UUID, params: PageParams) -> dict[str, Any]:
    repo = PaymentRepository(db)
    return await repo.page(repo.user_stmt(user_id), params, lambda rows: [payment_out(p) for p in rows])


async def list_payments(db: AsyncSession, params: PageParams, *, status: str | None, reference: str | None,
                  user_id: uuid.UUID | None = None) -> dict[str, Any]:
    repo = PaymentRepository(db)
    return await repo.page(repo.admin_stmt(status=status, reference=reference, user_id=user_id), params,
                     lambda rows: [payment_out(p) for p in rows])


async def payments_for_export(db: AsyncSession, user_id: uuid.UUID) -> list[Payment]:
    return await PaymentRepository(db).for_user(user_id)


async def list_refunds(db: AsyncSession, params: PageParams, status: str | None) -> dict[str, Any]:
    repo = RefundRepository(db)
    return await repo.page(repo.stmt(status), params, lambda rows: [refund_out(r) for r in rows])


async def list_cases(db: AsyncSession, params: PageParams, status: str | None) -> dict[str, Any]:
    repo = CaseRepository(db)
    return await repo.page(repo.stmt(status), params)


async def order_financials(db: AsyncSession, order_id: uuid.UUID) -> dict[str, Any]:
    order = await commerce.get_order(db, order_id)
    if order is None:
        raise NotFound("Order not found.")
    return {"order": commerce.serialise(await commerce.order_out(db, order)),
            "payments": [payment_out(p) for p in await PaymentRepository(db).for_order(order.id)],
            "refunds": [refund_out(r) for r in await RefundRepository(db).for_order(order.id)]}


async def finance_report(db: AsyncSession, days: int) -> dict[str, Any]:
    since = utcnow() - timedelta(days=days)
    payments = PaymentRepository(db)
    count, gross, refunded = await payments.totals_since(since)
    p_count, p_gross, p_refunded = await payments.totals_since(since - timedelta(days=days), since)
    return {
        "period_days": days, "currency": settings.CURRENCY,
        "paid_orders": count, "gross_kobo": gross, "refunded_kobo": refunded, "net_kobo": gross - refunded,
        "previous": {"paid_orders": p_count, "gross_kobo": p_gross, "refunded_kobo": p_refunded, "net_kobo": p_gross - p_refunded},
        **await commerce.sales_breakdown(db, since),
        "orders_by_status": await commerce.order_status_counts(db, since),
        "open_reconciliation_cases": await CaseRepository(db).open_count(),
        "pending_refunds": await RefundRepository(db).open_count(),
        "daily": [{"day": d.isoformat(), "payments": c, "gross_kobo": int(s or 0)}
                  for d, c, s in await payments.daily_since(since)],
    }


async def payment_detail(db: AsyncSession, payment_id: uuid.UUID) -> dict[str, Any]:
    """Everything finance needs to resolve a payment query on one screen."""
    p = await PaymentRepository(db).get(payment_id)
    if p is None:
        raise NotFound("Payment not found.")
    return {"payment": payment_out(p),
            "refunds": [refund_out(r) for r in await RefundRepository(db).for_order(p.order_id) if r.payment_id == p.id],
            "reconciliation_cases": await CaseRepository(db).for_payment(p.id),
            "webhook_events": await WebhookEventRepository(db).for_reference(p.reference)}


async def admin_verify_payment(db: AsyncSession, actor_id: uuid.UUID, payment_id: uuid.UUID) -> dict[str, Any]:
    """Ask Paystack for the authoritative status now and apply it (e.g. "I paid but got nothing").
    Uses the same server-to-server path as webhooks, so it can never mark an unpaid order as paid."""
    if await PaymentRepository(db).get(payment_id) is None:
        raise NotFound("Payment not found.")
    outcome = await reconcile_payment(db, payment_id)
    audit.record(db, action="payments.manual_verification", actor_id=actor_id, resource_type="payment",
                 resource_id=payment_id, details={"outcome": outcome})
    await db.commit()
    return {"outcome": outcome, "payment": payment_out(await PaymentRepository(db).get(payment_id))}


async def get_refund(db: AsyncSession, refund_id: uuid.UUID) -> dict[str, Any]:
    r = await RefundRepository(db).get(refund_id)
    if r is None:
        raise NotFound("Refund not found.")
    return refund_out(r)


async def admin_sync_refund(db: AsyncSession, actor_id: uuid.UUID, refund_id: uuid.UUID) -> dict[str, Any]:
    """Re-check a PROCESSING refund with the provider and apply the result."""
    r = await RefundRepository(db).get(refund_id)
    if r is None:
        raise NotFound("Refund not found.")
    if r.status != RefundStatus.PROCESSING:
        raise Conflict("Only refunds being processed can be re-checked.", code="REFUND_NOT_PROCESSING",
                       details={"status": r.status})
    await sync_refund(db, refund_id)
    audit.record(db, action="refunds.manual_sync", actor_id=actor_id, resource_type="refund", resource_id=refund_id)
    await db.commit()
    return {"refund": await get_refund(db, refund_id)}


async def get_case(db: AsyncSession, case_id: uuid.UUID) -> ReconciliationCase:
    case = await CaseRepository(db).get(case_id)
    if case is None:
        raise NotFound("Reconciliation case not found.")
    return case


async def list_webhook_events(db: AsyncSession, params: PageParams, *, status: str | None, reference: str | None,
                        event_type: str | None) -> dict[str, Any]:
    repo = WebhookEventRepository(db)
    return await repo.page(repo.stmt(status=status, reference=reference, event_type=event_type), params)


async def get_webhook_event(db: AsyncSession, event_id: uuid.UUID) -> Any:
    ev = await WebhookEventRepository(db).get(event_id)
    if ev is None:
        raise NotFound("Webhook event not found.")
    return ev


async def reprocess_webhook_event(db: AsyncSession, actor_id: uuid.UUID, event_id: uuid.UUID) -> Any:
    """Re-run an IGNORED event (e.g. it arrived before the payment it refers to was recorded). Processing always
    re-verifies with the provider before changing state, so replaying an event is safe."""
    events = WebhookEventRepository(db)
    ev = await events.get_for_update(event_id)
    if ev is None:
        raise NotFound("Webhook event not found.")
    if ev.status == "PROCESSED":
        raise Conflict("Event was already processed successfully.", code="ALREADY_PROCESSED")
    ev.status, ev.note, ev.processed_at = "RECEIVED", None, None
    audit.record(db, action="payments.webhook_reprocessed", actor_id=actor_id, resource_type="webhook_event",
                 resource_id=ev.id)
    await db.commit()
    await process_webhook_event(db, event_id)
    return await events.get(event_id)


async def work_queue_counts(db: AsyncSession) -> dict[str, int]:
    return {"open_reconciliation_cases": await CaseRepository(db).open_count(),
            "refunds_awaiting_action": await RefundRepository(db).open_count(),
            "webhooks_ignored": await WebhookEventRepository(db).count_status("IGNORED")}


async def run_reconciliation_as(db: AsyncSession, actor_id: uuid.UUID) -> dict[str, int]:
    stats = await run_reconciliation(db)
    audit.record(db, action="payments.reconciliation_run", actor_id=actor_id, details=stats)
    await db.commit()
    return stats


# ===================================================================================== initialisation
async def initialise_payment(db: AsyncSession, user_id: uuid.UUID, email: str, order_id: uuid.UUID) -> tuple[int, dict[str, Any]]:
    order = await commerce.lock_owned_order(db, order_id, user_id)
    if order is None:
        raise NotFound("Order not found.")
    await _require_known_order(db, order)
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise Conflict("Order is not awaiting payment.", code="ORDER_NOT_PAYABLE", details={"status": order.status})
    if order.expires_at <= utcnow():
        if not await has_active_payment(db, order.id):
            commerce.transition_order(order, OrderStatus.EXPIRED)
            await commerce.release_discount(db, order)
            await db.commit()
        raise Conflict("This order has expired. Please check out again.", code="ORDER_EXPIRED")
    payments = PaymentRepository(db)
    existing = await payments.active_for_order(order.id, lock=True)
    if existing is not None:
        if existing.status == PaymentStatus.PENDING and existing.authorization_url:
            await db.commit()
            return 200, payment_out(existing)  # one active payment intention per order
        raise Conflict("A payment attempt for this order is being confirmed.", code="PAYMENT_IN_PROGRESS",
                       details={"payment_id": str(existing.id), "status": existing.status})
    attempts = await payments.attempts(order.id)
    if attempts >= 10:
        raise Conflict("Too many payment attempts for this order.", code="PAYMENT_ATTEMPTS_EXCEEDED")
    short_ref = await _payment_reference(db)
    payment = Payment(order_id=order.id, user_id=user_id, provider=get_payment_provider().name,
                      reference=short_ref, short_ref=short_ref, amount_kobo=order.total_kobo, currency=order.currency,
                      status=PaymentStatus.INITIALISING, attempt_number=attempts + 1)
    payments.add(payment)  # flushed by the commit below so a unique-index race lands in the IntegrityError handler
    audit.record(db, action="payments.initialise", actor_id=user_id, resource_type="payment", resource_id=payment.id,
                 details={"order_id": str(order.id), "amount_kobo": order.total_kobo, "reference": payment.reference})
    try:
        await db.commit()  # stable reference persisted BEFORE contacting the provider; locks released
    except IntegrityError:
        await db.rollback()  # a concurrent request created the active attempt first
        raise Conflict("A payment attempt for this order already exists.", code="PAYMENT_IN_PROGRESS")
    return await _call_initialise(db, payment, email, order.order_reference)


async def _call_initialise(db: AsyncSession, payment: Payment, email: str, order_reference: str) -> tuple[int, dict[str, Any]]:
    provider = get_payment_provider()
    try:
        result = await provider.initialize(
            reference=payment.reference, amount_kobo=payment.amount_kobo, currency=payment.currency, email=email,
            callback_url=f"{settings.PAYMENT_CALLBACK_URL}?reference={payment.reference}",
            metadata={"order_reference": order_reference, "payment_id": str(payment.id)},
        )
    except ProviderTimeout as exc:
        p = await PaymentRepository(db).get_for_update(payment.id)
        if p.status == PaymentStatus.INITIALISING:
            transition_payment(p, PaymentStatus.UNKNOWN)
            p.failure_reason = f"initialise outcome unknown: {exc}"[:300]
            _open_case_flag(db, p, "UNKNOWN_OUTCOME")
        await db.commit()
        return 202, {**payment_out(p), "message": "Payment status is being confirmed. Do not pay again."}
    except ProviderError as exc:
        p = await PaymentRepository(db).get_for_update(payment.id)
        if p.status == PaymentStatus.INITIALISING:
            transition_payment(p, PaymentStatus.FAILED)
            p.failure_reason = str(exc)[:300]
            await emit(db, "payment.failed", {"payment_id": p.id, "order_id": p.order_id, "reason": p.failure_reason})
        await db.commit()
        raise PaymentGatewayError(details={"payment_id": str(p.id)})
    p = await PaymentRepository(db).get_for_update(payment.id)
    if p.status in (PaymentStatus.INITIALISING, PaymentStatus.UNKNOWN):
        transition_payment(p, PaymentStatus.PENDING)
        p.authorization_url = result.authorization_url
        p.access_code = result.access_code
        p.failure_reason = None
    await db.commit()
    return 201, payment_out(p)


def _open_case_flag(db: AsyncSession, p: Payment, kind: str) -> None:
    """Lightweight marker; real discrepancy cases are opened by reconciliation."""
    log.warning("payment_requires_reconciliation", payment_id=str(p.id), kind=kind)


async def retry_payment(db: AsyncSession, user_id: uuid.UUID, email: str, payment_id: uuid.UUID) -> tuple[int, dict[str, Any]]:
    p = await PaymentRepository(db).get(payment_id)
    if p is None or p.user_id != user_id:
        raise NotFound("Payment not found.")
    if p.status in SETTLED_PAYMENT_STATES:
        raise Conflict("This payment has already succeeded.", code="ALREADY_PAID")
    if p.status in (PaymentStatus.UNKNOWN, PaymentStatus.INITIALISING, PaymentStatus.PENDING):
        # Never charge blindly after a timeout: establish the authoritative status first.
        outcome = await reconcile_payment(db, p.id)
        p = await PaymentRepository(db).get(payment_id)
        await db.refresh(p)
        if outcome == "succeeded":
            return 200, payment_out(p)
        if p.status == PaymentStatus.PENDING and p.authorization_url:
            return 200, payment_out(p)
        if p.status == PaymentStatus.PENDING and not p.authorization_url:
            # The provider holds an unpaid transaction whose checkout link never reached the customer, so it
            # cannot be paid. Supersede it; any unexpected later settlement is caught as a duplicate.
            locked = await PaymentRepository(db).get_for_update(p.id)
            transition_payment(locked, PaymentStatus.FAILED)
            locked.failure_reason = "superseded: checkout link was never delivered"
            await db.commit()
            p = locked
        if p.status in (PaymentStatus.UNKNOWN, PaymentStatus.INITIALISING):
            raise Conflict("Payment status is still being confirmed with the provider.", code="PAYMENT_IN_PROGRESS",
                           headers={"Retry-After": "30"})
    if p.status in (PaymentStatus.FAILED, PaymentStatus.EXPIRED):
        return await initialise_payment(db, user_id, email, p.order_id)
    raise Conflict("Payment cannot be retried.", code="PAYMENT_NOT_RETRYABLE")


# ===================================================================================== webhooks
def _event_key(payload: dict[str, Any]) -> str:
    data = payload.get("data") or {}
    parts = [str(payload.get("event")), str(data.get("id")), str(data.get("reference") or data.get("transaction_reference")),
             str(data.get("status"))]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


# Only what processing and audit need is persisted. Provider payloads also carry the customer's e-mail, name,
# phone, IP address and card BIN/last4 — storing those would duplicate PII and cardholder data outside the
# systems that must hold it (data minimisation, NDPA / PCI DSS scope reduction). payload_hash keeps integrity.
_WEBHOOK_DATA_FIELDS = ("id", "reference", "transaction_reference", "refund_reference", "status", "amount",
                        "currency", "paid_at", "channel", "gateway_response", "domain")


def minimise_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    kept = {k: data[k] for k in _WEBHOOK_DATA_FIELDS if k in data and isinstance(data[k], (str, int, float, bool))}
    return {"event": str(payload.get("event"))[:64], "data": kept}


async def accept_webhook(db: AsyncSession, raw_body: bytes, signature: str | None) -> bool:
    """Durably accept a signed provider event. Returns True if newly stored, False if duplicate."""
    provider = get_payment_provider()
    if not provider.verify_signature(raw_body, signature):
        audit.record(db, action="payments.webhook_rejected", outcome="FAILURE", details={"reason": "invalid_signature"})
        await db.commit()
        raise Forbidden("Invalid webhook signature.", code="INVALID_SIGNATURE")
    try:
        payload = json.loads(raw_body)
    except ValueError:
        payload = None
    # Explicit checks, not `assert` (stripped under python -O).
    if not isinstance(payload, dict) or "event" not in payload or not isinstance(payload.get("data") or {}, dict):
        raise ValidationFailed("Malformed webhook payload.", code="MALFORMED_WEBHOOK")
    data = payload.get("data") or {}
    inserted = await WebhookEventRepository(db).insert_if_new(dict(
        id=uuid.uuid4(), provider=provider.name, event_key=_event_key(payload), event_type=str(payload["event"])[:64],
        reference=str(data.get("reference") or data.get("transaction_reference") or "")[:64] or None,
        payload_hash=hashlib.sha256(raw_body).hexdigest(), payload=minimise_webhook(payload), status="RECEIVED",
        received_at=utcnow()))
    if inserted is not None:
        await emit(db, "webhook.paystack", {"webhook_event_id": inserted}, dedupe_key=f"webhook:{inserted}")
    await db.commit()
    return inserted is not None


async def process_webhook_event(db: AsyncSession, webhook_event_id: uuid.UUID) -> None:
    events = WebhookEventRepository(db)
    ev = await events.get(webhook_event_id)
    if ev is None or ev.status != "RECEIVED":
        return
    data = ev.payload.get("data") or {}
    note = None
    if ev.event_type == "charge.success":
        payment = await PaymentRepository(db).by_reference(data.get("reference"))
        if payment is None:
            note = "unknown reference"
            await _open_case(db, kind="UNKNOWN_REFERENCE", payment=None, provider_reference=data.get("reference"),
                       details={"amount": data.get("amount"), "currency": data.get("currency")})
        else:
            await reconcile_payment(db, payment.id)  # re-verifies server-to-server before any state change
    elif ev.event_type in ("refund.processed", "refund.failed", "refund.pending", "refund.processing"):
        refund = None
        if data.get("id") is not None:
            refund = await RefundRepository(db).by_provider_id(str(data["id"]))
        if refund is None and data.get("refund_reference"):
            refund = await RefundRepository(db).by_reference(str(data["refund_reference"]))
        if refund is None:
            note = "unknown refund"
        else:
            await sync_refund(db, refund.id)
    else:
        note = "event type not handled"
    ev = await events.get(webhook_event_id)
    ev.status = "PROCESSED" if note is None else "IGNORED"
    ev.note = note
    ev.processed_at = utcnow()
    await db.commit()


# ===================================================================================== verification
async def reconcile_payment(db: AsyncSession, payment_id: uuid.UUID) -> str:
    """Ask the provider for the authoritative status and apply it. Returns a short outcome label."""
    p = await PaymentRepository(db).get(payment_id)
    if p is None:
        return "missing"
    provider = get_payment_provider()
    try:
        info = await provider.verify(p.reference)
    except ProviderTimeout:
        await _touch(db, payment_id)
        return "unreachable"
    except ProviderNotFound:
        return await _apply_not_found(db, payment_id)
    except ProviderError as exc:
        log.warning("verify_rejected", payment_id=str(payment_id), error=str(exc)[:200])
        await _touch(db, payment_id)
        return "unreachable"
    if info.status == "success":
        return await confirm_payment(db, payment_id, info)
    if info.status in ("failed", "reversed"):
        return await _apply_failed(db, payment_id, info)
    if info.status == "abandoned":
        return await _apply_abandoned(db, payment_id, info)
    # pending / ongoing / processing — make sure local state reflects an in-flight checkout
    p = await PaymentRepository(db).get_for_update(payment_id)
    if p.status in (PaymentStatus.UNKNOWN, PaymentStatus.INITIALISING):
        transition_payment(p, PaymentStatus.PENDING)
    p.provider_status = info.status
    p.last_checked_at = utcnow()
    await db.commit()
    return "pending"


async def _touch(db: AsyncSession, payment_id: uuid.UUID) -> None:
    p = await PaymentRepository(db).get_for_update(payment_id)
    p.last_checked_at = utcnow()
    await db.commit()


async def _apply_not_found(db: AsyncSession, payment_id: uuid.UUID) -> str:
    p = await PaymentRepository(db).get_for_update(payment_id)
    # The provider never registered the reference: no charge can exist, so a new attempt is safe.
    if p.status in (PaymentStatus.INITIALISING, PaymentStatus.UNKNOWN, PaymentStatus.CREATED) and \
            p.created_at < utcnow() - timedelta(seconds=30):
        transition_payment(p, PaymentStatus.FAILED)
        p.failure_reason = "not registered with provider"
        p.last_checked_at = utcnow()
        await db.commit()
        return "failed"
    p.last_checked_at = utcnow()
    await db.commit()
    return "not_found"


async def _apply_failed(db: AsyncSession, payment_id: uuid.UUID, info: TransactionInfo) -> str:
    p = await PaymentRepository(db).get_for_update(payment_id)
    if p.status in ACTIVE_PAYMENT_STATES:
        transition_payment(p, PaymentStatus.FAILED)
        p.provider_status = info.status
        p.failure_reason = (info.gateway_response or info.status)[:300]
        await emit(db, "payment.failed", {"payment_id": p.id, "order_id": p.order_id, "reason": p.failure_reason},
             dedupe_key=f"payment.failed:{p.id}")
    p.last_checked_at = utcnow()
    await db.commit()
    return "failed"


async def _apply_abandoned(db: AsyncSession, payment_id: uuid.UUID, info: TransactionInfo) -> str:
    p = await PaymentRepository(db).get_for_update(payment_id)
    order = await commerce.get_order(db, p.order_id)
    p.provider_status = info.status
    p.last_checked_at = utcnow()
    if p.status in ACTIVE_PAYMENT_STATES and order.expires_at <= utcnow():
        transition_payment(p, PaymentStatus.FAILED if p.status in (PaymentStatus.CREATED, PaymentStatus.INITIALISING)
                           else PaymentStatus.EXPIRED)
        await db.commit()
        return "expired"
    if p.status in (PaymentStatus.UNKNOWN, PaymentStatus.INITIALISING):
        transition_payment(p, PaymentStatus.PENDING)
    await db.commit()
    return "pending"


async def confirm_payment(db: AsyncSession, payment_id: uuid.UUID, info: TransactionInfo) -> str:
    """Apply a provider-verified successful charge atomically (plan §12.2 steps 13–20)."""
    from app.modules.fulfilment.service import create_entitlements
    from app.modules.receipts.service import issue_receipt
    from app.modules.subscriptions.access import activate

    # Keep the settlement boundary safe even if a future caller omits the
    # provider-status check performed by reconciliation.
    if info.status != "success":
        raise Conflict("Only successful payments may be confirmed.", code="PAYMENT_NOT_SUCCESSFUL")

    p0 = await PaymentRepository(db).get(payment_id)
    order = await commerce.get_order(db, p0.order_id, lock=True)
    await _require_known_order(db, order)
    p = await PaymentRepository(db).get_for_update(payment_id)
    await db.refresh(p)
    if p.status in SETTLED_PAYMENT_STATES:
        await db.commit()
        return "succeeded"  # idempotent: duplicate webhook / repeated reconciliation
    problems = []
    if info.reference != p.reference:
        problems.append("reference_mismatch")
    if info.amount_kobo != p.amount_kobo:
        problems.append("amount_mismatch")
    if info.currency.upper() != p.currency:
        problems.append("currency_mismatch")
    if problems:
        p.provider_status = info.status
        p.failure_reason = ",".join(problems)
        p.last_checked_at = utcnow()
        if p.status in (PaymentStatus.INITIALISING, PaymentStatus.PENDING):
            transition_payment(p, PaymentStatus.UNKNOWN)
        await _open_case(db, kind="AMOUNT_MISMATCH" if "amount_mismatch" in problems else "CURRENCY_MISMATCH", payment=p,
                   details={"problems": problems, "provider_amount": info.amount_kobo, "provider_currency": info.currency,
                            "expected_amount": p.amount_kobo})
        audit.record(db, action="payments.verification_rejected", outcome="FAILURE", resource_type="payment",
                     resource_id=p.id, details={"problems": problems})
        await db.commit()
        return "rejected"
    now = utcnow()
    transition_payment(p, PaymentStatus.SUCCEEDED)
    p.provider_transaction_id = info.provider_id
    p.provider_status = info.status
    p.channel = info.channel
    p.paid_at = info.paid_at or now
    p.verified_at = now
    p.last_checked_at = now
    p.failure_reason = None
    await db.flush()
    already_allocated = await PaymentRepository(db).other_allocation(order.id, p.id)
    if already_allocated is not None or order.status not in (OrderStatus.PENDING_PAYMENT, OrderStatus.EXPIRED,
                                                             OrderStatus.CANCELLED):
        # Additional external settlement for an order that is already paid: record and escalate (plan §10.7).
        await _open_case(db, kind="DUPLICATE_SETTLEMENT", payment=p,
                   details={"order_status": order.status, "allocated_payment_id": str(already_allocated)})
        audit.record(db, action="payments.duplicate_settlement", outcome="ESCALATED", resource_type="payment",
                     resource_id=p.id, details={"order_id": str(order.id)})
        await db.commit()
        return "duplicate"
    p.allocated = True
    late = order.status != OrderStatus.PENDING_PAYMENT
    commerce.transition_order(order, OrderStatus.PAID)
    order.paid_at = p.paid_at
    await commerce.consume_discount(db, order)
    items: list[Any]
    if _is_subscription(order):  # grants exam practice only, never PDF materials
        entitlements = []
        _, items = await activate(db, order, p)
    else:
        items = await commerce.order_items(db, order.id)
        entitlements = await create_entitlements(db, order, items)
    receipt = await issue_receipt(db, order, p, items)
    await emit(db, "payment.succeeded", {"payment_id": p.id, "order_id": order.id, "user_id": order.user_id,
                                   "order_reference": order.order_reference, "amount_kobo": p.amount_kobo,
                                   "sale_kind": order.sale_kind},
         dedupe_key=f"payment.succeeded:{p.id}")
    await emit(db, "receipt.issued", {"receipt_id": receipt.id, "user_id": order.user_id}, dedupe_key=f"receipt.issued:{receipt.id}")
    for ent in entitlements:
        if ent.file_version_id is not None:
            await emit(db, "entitlement.created", {"entitlement_id": ent.id, "order_id": order.id, "user_id": order.user_id},
                 dedupe_key=f"entitlement.created:{ent.id}")
    audit.record(db, action="payments.verified", resource_type="payment", resource_id=p.id,
                 details={"order_id": str(order.id), "amount_kobo": p.amount_kobo, "late_settlement": late})
    audit.record(db, action="receipts.issued", resource_type="receipt", resource_id=receipt.id,
                 details={"receipt_number": receipt.receipt_number})
    await db.commit()
    return "succeeded"


async def _open_case(db: AsyncSession, *, kind: str, payment: Payment | None, details: dict[str, Any],
               provider_reference: str | None = None) -> ReconciliationCase | None:
    if payment is not None:
        existing = await CaseRepository(db).open_case(kind, payment.id)
        if existing:
            return existing
    case = ReconciliationCase(kind=kind, payment_id=payment.id if payment else None,
                              order_id=payment.order_id if payment else None,
                              provider_reference=provider_reference or (payment.reference if payment else None),
                              details=details)
    await CaseRepository(db).add_and_flush(case)
    await emit(db, "payment.reconciliation_required", {"case_id": case.id, "kind": kind,
                                                 "summary": f"payment={payment.reference if payment else provider_reference}"},
         dedupe_key=f"recon:{case.id}")
    return case


# ===================================================================================== scheduled reconciliation
async def run_reconciliation(db: AsyncSession) -> dict[str, int]:
    """Scheduled task (plan §12.4)."""
    stats = {"checked": 0, "succeeded": 0, "failed": 0, "expired": 0, "orders_expired": 0, "refunds_synced": 0,
             "mismatches": 0}
    now = utcnow()
    stale = now - timedelta(minutes=settings.PAYMENT_PENDING_RECONCILE_MINUTES)
    ids = await PaymentRepository(db).stale_in_flight_ids(stale)
    await db.commit()
    for pid in ids:
        stats["checked"] += 1
        outcome = await reconcile_payment(db, pid)
        if outcome in ("succeeded", "failed", "expired"):
            stats[outcome] += 1
    # Provider-side view: settlements we have not recorded (missed webhooks, duplicates, unknown references).
    try:
        txs = await get_payment_provider().list_transactions(now - timedelta(days=2))
    except (ProviderTimeout, ProviderError):
        txs = []
    for tx in txs:
        if tx.status != "success":
            continue
        p = await PaymentRepository(db).by_reference(tx.reference)
        if p is None:
            if _is_our_reference(tx.reference) and not await CaseRepository(db).exists_for_reference(tx.reference):
                await _open_case(db, kind="UNKNOWN_REFERENCE", payment=None, provider_reference=tx.reference,
                           details={"amount": tx.amount_kobo})
                await db.commit()
                stats["mismatches"] += 1
            continue
        if p.status not in SETTLED_PAYMENT_STATES:
            if await confirm_payment(db, p.id, tx) == "succeeded":
                stats["succeeded"] += 1
    stats["orders_expired"] = await commerce.expire_orders(db)
    for rid in await RefundRepository(db).processing_ids():
        await sync_refund(db, rid)
        stats["refunds_synced"] += 1
    await db.commit()
    log.info("reconciliation_run", **stats)
    return stats


# ===================================================================================== refunds
def _refund_reference() -> str:
    from app.core.formatting import digits

    return f"PZR-{digits(12)}"  # refund reference, same style as payment IDs


def refund_out(r: Refund) -> dict[str, Any]:
    return {"id": str(r.id), "payment_id": str(r.payment_id), "order_id": str(r.order_id), "reference": r.reference,
            "amount_kobo": r.amount_kobo, "reason": r.reason, "status": r.status, "revoke_access": r.revoke_access,
            "requested_by": str(r.requested_by), "approved_by": str(r.approved_by) if r.approved_by else None,
            "decision_note": r.decision_note, "failure_reason": r.failure_reason,
            "created_at": r.created_at.isoformat(), "completed_at": r.completed_at.isoformat() if r.completed_at else None}


async def request_refund(db: AsyncSession, actor_id: uuid.UUID, payment_id: uuid.UUID, amount_kobo: int | None, reason: str,
                   revoke_access: bool) -> tuple[int, dict[str, Any]]:
    p0 = await PaymentRepository(db).get(payment_id)
    if p0 is None:
        raise NotFound("Payment not found.")
    order = await commerce.get_order(db, p0.order_id, lock=True)
    await _require_known_order(db, order)
    p = await PaymentRepository(db).get_for_update(payment_id)
    if p.status not in (PaymentStatus.SUCCEEDED, PaymentStatus.PARTIALLY_REFUNDED) or p.verified_at is None:
        raise Conflict("Only verified, settled payments can be refunded.", code="PAYMENT_NOT_REFUNDABLE")
    if p.provider == MANUAL_PROVIDER:
        raise Conflict("This was an offline payment recorded by an admin: refund it the same way it was paid, then "
                       "revoke the customer's access.", code="OFFLINE_PAYMENT")
    amount = amount_kobo or (p.amount_kobo - p.refunded_kobo)
    reserved = await RefundRepository(db).reserved_amount(p.id)
    if amount <= 0 or reserved + amount > p.amount_kobo:
        raise Conflict("Refund exceeds the refundable balance.", code="REFUND_LIMIT_EXCEEDED",
                       details={"refundable_kobo": max(p.amount_kobo - reserved, 0)})
    r = Refund(payment_id=p.id, order_id=p.order_id, reference=_refund_reference(), amount_kobo=amount,
               reason=reason, revoke_access=revoke_access, requested_by=actor_id, status=RefundStatus.PENDING_APPROVAL)
    await RefundRepository(db).add_and_flush(r)
    await emit(db, "refund.requested", {"refund_id": r.id, "payment_id": p.id, "amount_kobo": amount})
    audit.record(db, action="refunds.requested", actor_id=actor_id, resource_type="refund", resource_id=r.id,
                 details={"payment_id": str(p.id), "amount_kobo": amount})
    await db.commit()
    if amount <= settings.REFUND_AUTO_APPROVAL_LIMIT_KOBO:
        return await decide_refund(db, actor_id, r.id, "APPROVE", "auto-approved below threshold", auto=True)
    return 201, refund_out(r)


async def decide_refund(db: AsyncSession, actor_id: uuid.UUID, refund_id: uuid.UUID, decision: str, note: str | None,
                  auto: bool = False, *, is_owner: bool = False) -> tuple[int, dict[str, Any]]:
    r0 = await RefundRepository(db).get(refund_id)
    if r0 is None:
        raise NotFound("Refund not found.")
    order = await commerce.get_order(db, r0.order_id, lock=True)
    await _require_known_order(db, order)
    await PaymentRepository(db).get_for_update(r0.payment_id)
    r = await RefundRepository(db).get_for_update(refund_id)
    await db.refresh(r)
    if r.status != RefundStatus.PENDING_APPROVAL:
        raise Conflict("Refund has already been decided.", code="REFUND_ALREADY_DECIDED", details={"status": r.status})
    if not auto and not is_owner and r.requested_by == actor_id:
        raise Forbidden("A different finance officer must approve this refund.", code="MAKER_CHECKER")
    r.approved_by = actor_id
    r.auto_approved, r.owner_approved = auto, is_owner  # the CHECK admits approver == requester only with one of these
    r.decision_note = note
    if decision == "REJECT":
        r.status = RefundStatus.REJECTED
        audit.record(db, action="refunds.rejected", actor_id=actor_id, resource_type="refund", resource_id=r.id)
        await db.commit()
        return 200, refund_out(r)
    r.status = RefundStatus.PROCESSING
    audit.record(db, action="refunds.approved", actor_id=actor_id, resource_type="refund", resource_id=r.id,
                 details={"amount_kobo": r.amount_kobo, "auto": auto, "own_request": r.requested_by == actor_id})
    await db.commit()  # release locks before contacting the provider
    p = await PaymentRepository(db).get(r.payment_id)
    try:
        info = await get_payment_provider().refund(transaction_reference=p.reference, amount_kobo=r.amount_kobo,
                                             refund_reference=r.reference)
    except ProviderTimeout:
        log.warning("refund_outcome_unknown", refund_id=str(r.id))
        await _open_case(db, kind="REFUND_OUTCOME_UNKNOWN", payment=p, details={"refund_id": str(r.id)})
        await db.commit()
        return 202, {**refund_out(r), "message": "Refund submitted; confirmation pending reconciliation."}
    except ProviderError as exc:
        r = await RefundRepository(db).get_for_update(refund_id)
        r.status = RefundStatus.FAILED
        r.failure_reason = str(exc)[:300]
        order = await commerce.get_order(db, r.order_id)
        await emit(db, "refund.failed", {"refund_id": r.id, "user_id": order.user_id, "order_reference": order.order_reference,
                                   "amount_kobo": r.amount_kobo, "status": "FAILED"}, dedupe_key=f"refund.failed:{r.id}")
        await _open_case(db, kind="REFUND_FAILED", payment=p, details={"refund_id": str(r.id), "error": str(exc)[:200]})
        audit.record(db, action="refunds.provider_failed", outcome="FAILURE", resource_type="refund", resource_id=r.id)
        await db.commit()
        return 200, refund_out(r)
    r = await RefundRepository(db).get_for_update(refund_id)
    r.provider_refund_id = info.provider_refund_id
    r.provider_status = info.status
    await db.commit()
    if info.status == "processed":
        await _complete_refund(db, refund_id)
    return 200, refund_out(await RefundRepository(db).get(refund_id))


async def sync_refund(db: AsyncSession, refund_id: uuid.UUID) -> None:
    """Verify a refund's status with the provider before changing local state."""
    r = await RefundRepository(db).get(refund_id)
    if r is None or r.status != RefundStatus.PROCESSING:
        return
    provider = get_payment_provider()
    try:
        if r.provider_refund_id:
            info = await provider.fetch_refund(r.provider_refund_id)
        else:
            return  # submission outcome unknown; finance resolves via reconciliation case after review
    except (ProviderTimeout, ProviderError):
        return
    r = await RefundRepository(db).get_for_update(refund_id)
    r.provider_status = info.status
    await db.commit()
    if info.status == "processed":
        await _complete_refund(db, refund_id)
    elif info.status == "failed":
        r = await RefundRepository(db).get_for_update(refund_id)
        r.status = RefundStatus.FAILED
        r.failure_reason = "provider reported failure"
        order = await commerce.get_order(db, r.order_id)
        await emit(db, "refund.failed", {"refund_id": r.id, "user_id": order.user_id, "order_reference": order.order_reference,
                                   "amount_kobo": r.amount_kobo, "status": "FAILED"}, dedupe_key=f"refund.failed:{r.id}")
        await db.commit()


async def _complete_refund(db: AsyncSession, refund_id: uuid.UUID) -> None:
    from app.modules.fulfilment.service import revoke_order_entitlements
    from app.modules.subscriptions.access import revoke_for_order

    r0 = await RefundRepository(db).get(refund_id)
    order = await commerce.get_order(db, r0.order_id, lock=True)
    await _require_known_order(db, order)
    p = await PaymentRepository(db).get_for_update(r0.payment_id)
    r = await RefundRepository(db).get_for_update(refund_id)
    await db.refresh(r)
    await db.refresh(p)
    if r.status != RefundStatus.PROCESSING:
        await db.commit()
        return
    r.status = RefundStatus.COMPLETED
    r.completed_at = utcnow()
    p.refunded_kobo += r.amount_kobo  # CHECK refunded_kobo <= amount_kobo is the last line of defence
    full = p.refunded_kobo == p.amount_kobo
    transition_payment(p, PaymentStatus.REFUNDED if full else PaymentStatus.PARTIALLY_REFUNDED)
    if p.allocated and order.status in (OrderStatus.PAID, OrderStatus.PARTIALLY_REFUNDED):
        commerce.transition_order(order, OrderStatus.REFUNDED if full else OrderStatus.PARTIALLY_REFUNDED)
        if full and r.revoke_access:
            if _is_subscription(order):
                await revoke_for_order(db, order.user_id, order.id, f"refund {r.reference}")
            else:
                await revoke_order_entitlements(db, order.id, reason=f"refund {r.reference}")
    await emit(db, "refund.completed", {"refund_id": r.id, "user_id": order.user_id, "order_reference": order.order_reference,
                                  "amount_kobo": r.amount_kobo, "status": "COMPLETED"}, dedupe_key=f"refund.completed:{r.id}")
    audit.record(db, action="refunds.completed", resource_type="refund", resource_id=r.id,
                 details={"payment_id": str(p.id), "amount_kobo": r.amount_kobo, "payment_status": p.status})
    await db.commit()


# ===================================================================================== case resolution
async def resolve_case(db: AsyncSession, actor_id: uuid.UUID, case_id: uuid.UUID, action: str, note: str) -> tuple[int, dict[str, Any]]:
    case = await CaseRepository(db).get_for_update(case_id)
    if case is None:
        raise NotFound("Reconciliation case not found.")
    if case.status != "OPEN":
        raise Conflict("Case already resolved.", code="CASE_RESOLVED")
    refund_payload = None
    if action == "REFUND_PAYMENT":
        if case.payment_id is None:
            raise Conflict("Case has no local payment to refund.", code="NO_PAYMENT")
        await db.commit()
        _, refund_payload = await request_refund(db, actor_id, case.payment_id, None, f"Reconciliation case {case.id}: {note}",
                                           revoke_access=False)
        case = await CaseRepository(db).get_for_update(case_id)
    elif action == "RECHECK":
        if case.payment_id:
            await db.commit()
            await reconcile_payment(db, case.payment_id)
            case = await CaseRepository(db).get_for_update(case_id)
    case.status = "RESOLVED"
    case.resolution = note
    case.resolution_action = action
    case.resolved_by = actor_id
    case.resolved_at = utcnow()
    audit.record(db, action="payments.reconciliation_resolved", actor_id=actor_id, resource_type="reconciliation_case",
                 resource_id=case.id, details={"action": action})
    await db.commit()
    return 200, {"id": str(case.id), "kind": case.kind, "status": case.status, "resolution_action": action,
                 "refund": refund_payload}


# ------------------------------------------------------------------------------------------- admin order actions
MANUAL_PROVIDER = "manual"


def _is_subscription(order: Any) -> bool:
    return order.sale_kind == "EXAM_SUBSCRIPTION"


async def _require_known_order(db: AsyncSession, order: Any) -> None:
    """A subscription order must say which plan it sells before any money moves on it."""
    from app.modules.subscriptions.access import order_lines

    if _is_subscription(order) and order.id not in await order_lines(db, [order.id]):
        raise Conflict("This order type cannot be processed: its plan is missing.", code="ORDER_KIND_UNSUPPORTED")


def _require_digital_order(order: Any) -> None:
    """Keep subscription orders out of actions that hand out or remove PDF materials."""
    if order.sale_kind != "DIGITAL_PRODUCT":
        raise Conflict("This order type has no downloadable materials.", code="ORDER_KIND_UNSUPPORTED")


async def admin_complete_order(db: AsyncSession, actor_id: uuid.UUID, order_id: uuid.UUID, *, manual: bool, note: str | None,
                               allow_manual: bool) -> dict[str, Any]:
    """Complete a pending order: first ask Paystack whether the customer actually paid (the safe path). Only if
    Paystack has no successful payment, and the caller explicitly asks, record an offline payment (bank transfer,
    WhatsApp order) — which issues the receipt and unlocks the downloads exactly like a Paystack payment."""
    order = await commerce.get_order(db, order_id)
    if order is None:
        raise NotFound("Order not found.")
    await _require_known_order(db, order)
    if order.status not in (OrderStatus.PENDING_PAYMENT, OrderStatus.EXPIRED, OrderStatus.CANCELLED):
        raise Conflict("Only unpaid orders can be completed.", code="ORDER_NOT_PENDING", details={"status": order.status})

    # 1) Verify every attempt with Paystack (server to server; can never mark an unpaid order as paid).
    for p in await PaymentRepository(db).for_order(order.id):
        if p.provider != MANUAL_PROVIDER and p.status not in SETTLED_PAYMENT_STATES:
            if await reconcile_payment(db, p.id) == "succeeded":
                audit.record(db, action="orders.completed_verified", actor_id=actor_id, resource_type="order",
                             resource_id=order.id, details={"payment_id": str(p.id)})
                await db.commit()
                return {"outcome": "verified", "order": await commerce.order_out(db, await commerce.get_order(db, order.id))}
    if not manual:
        return {"outcome": "not_paid", "order": await commerce.order_out(db, await commerce.get_order(db, order.id))}

    # 2) Offline payment, recorded by the owner with a note.
    if not allow_manual:
        raise Forbidden("Only the super admin can record an offline payment.", code="MANUAL_PAYMENT_FORBIDDEN")
    if not note or len(note.strip()) < 5:
        raise ValidationFailed("Add a payment note (e.g. bank, date and transfer reference).", code="NOTE_REQUIRED")
    order = await commerce.get_order(db, order.id, lock=True)
    payments = PaymentRepository(db)
    for p in await payments.for_order(order.id):  # close abandoned Paystack attempts; a late settlement is still caught
        if p.status in (PaymentStatus.PENDING, PaymentStatus.UNKNOWN):
            pl = await payments.get_for_update(p.id)
            transition_payment(pl, PaymentStatus.EXPIRED)
        elif p.status in (PaymentStatus.CREATED, PaymentStatus.INITIALISING):
            pl = await payments.get_for_update(p.id)
            transition_payment(pl, PaymentStatus.FAILED)
    short_ref = await _payment_reference(db)
    payment = Payment(order_id=order.id, user_id=order.user_id, provider=MANUAL_PROVIDER, reference=short_ref,
                      short_ref=short_ref, amount_kobo=order.total_kobo, currency=order.currency,
                      status=PaymentStatus.INITIALISING, attempt_number=await payments.attempts(order.id) + 1,
                      channel="offline", failure_reason=None)
    payments.add(payment)
    await db.flush()
    audit.record(db, action="orders.completed_manually", actor_id=actor_id, resource_type="order", resource_id=order.id,
                 details={"payment_id": str(payment.id), "amount_kobo": order.total_kobo, "note": note.strip()[:300]})
    outcome = await confirm_payment(db, payment.id, TransactionInfo(
        reference=short_ref, status="success", amount_kobo=order.total_kobo, currency=order.currency,
        provider_id=f"manual-{short_ref}", paid_at=utcnow(), channel="offline", gateway_response=note.strip()[:300]))
    return {"outcome": "manual" if outcome == "succeeded" else outcome,
            "order": await commerce.order_out(db, await commerce.get_order(db, order.id))}


async def admin_grant_order_access(db: AsyncSession, actor_id: uuid.UUID, order_id: uuid.UUID, note: str) -> dict[str, Any]:
    """Give the order's materials to the customer's library at no charge (goodwill, support fix). The order itself
    stays unpaid; no receipt is issued. Revoke removes the access again."""
    from app.modules.fulfilment.service import create_entitlements

    order = await commerce.get_order(db, order_id, lock=True)
    if order is None:
        raise NotFound("Order not found.")
    _require_digital_order(order)
    items = await commerce.order_items(db, order.id)
    if not items:
        raise Conflict("This order has no materials.", code="ORDER_EMPTY")
    from app.modules.catalogue.service import lock_products
    from app.modules.fulfilment.models import Entitlement, EntitlementStatus

    # Match file publication's product-then-entitlement lock order when restoring pending access.
    await lock_products(db, [item.product_id for item in items])
    existing = {e.order_item_id: e for e in (await db.scalars(
        select(Entitlement).where(Entitlement.order_id == order.id).order_by(Entitlement.id).with_for_update()
    )).all()}
    for e in existing.values():  # previously revoked access comes back
        if e.status == EntitlementStatus.REVOKED:
            e.status, e.revoked_at, e.revoke_reason = EntitlementStatus.ACTIVE, None, None
            if e.file_version_id is not None and e.watermark_status == "PENDING":
                await emit(db, "entitlement.created", {"entitlement_id": e.id, "order_id": order.id, "user_id": order.user_id},
                           dedupe_key=f"entitlement.restored:{uuid.uuid4()}")
    created = await create_entitlements(db, order, [i for i in items if i.id not in existing])
    for ent in created:
        if ent.file_version_id is not None:
            await emit(db, "entitlement.created", {"entitlement_id": ent.id, "order_id": order.id, "user_id": order.user_id},
                 dedupe_key=f"entitlement.created:{ent.id}")
    audit.record(db, action="orders.access_granted", actor_id=actor_id, resource_type="order", resource_id=order.id,
                 details={"items": len(items), "note": note.strip()[:300]})
    await db.commit()
    return {"granted": len(items), "order": await commerce.order_out(db, await commerce.get_order(db, order.id))}


async def admin_revoke_order_access(db: AsyncSession, actor_id: uuid.UUID, order_id: uuid.UUID, reason: str) -> dict[str, Any]:
    """Remove the order's materials from the customer's library (downloads stop immediately)."""
    from app.modules.fulfilment.service import revoke_order_entitlements

    order = await commerce.get_order(db, order_id, lock=True)
    if order is None:
        raise NotFound("Order not found.")
    _require_digital_order(order)
    revoked = await revoke_order_entitlements(db, order.id, reason)
    audit.record(db, action="orders.access_revoked", actor_id=actor_id, resource_type="order", resource_id=order.id,
                 details={"revoked": revoked, "reason": reason.strip()[:300]})
    await db.commit()
    return {"revoked": revoked, "order": await commerce.order_out(db, await commerce.get_order(db, order.id))}
