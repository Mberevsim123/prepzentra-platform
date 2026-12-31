from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.exceptions import BadRequest
from app.core.rate_limit import hit
from app.core.schemas import Page, PageParams
from app.modules.commerce import service as commerce
from app.modules.commerce.schemas import DiscountIn, DiscountOut, DiscountUpdate, OrderOut
from app.modules.payments import service
from app.modules.payments.guards import customer_financial, staff_financial
from app.modules.payments.idempotency import idempotency_key, run_idempotent
from app.modules.payments.schemas import (
    CaseOut,
    OrderAccessIn,
    OrderActionOut,
    OrderCancelIn,
    OrderCompleteIn,
    PaymentDetailOut,
    PaymentOut,
    RefundDecisionIn,
    RefundIn,
    RefundOut,
    RefundSyncOut,
    ResolveIn,
    VerifyOutcomeOut,
    WebhookEventOut,
)

router = APIRouter(tags=["payments"])
webhook_router = APIRouter(tags=["webhooks"])
admin_router = APIRouter(prefix="/admin", tags=["admin: finance"])


# ============================================================================ customer payments
@router.post("/orders/{order_id}/payments", status_code=201, response_model=PaymentOut,
             responses={202: {"description": "Outcome unknown; reconciliation in progress"}})
async def create_payment(order_id: uuid.UUID, principal: Principal = Depends(customer_financial("payments.create_own", "payment_init")),
                   key: str = Depends(idempotency_key),
                   db: AsyncSession = Depends(get_db)):
    return await run_idempotent(
        actor_id=principal.user.id, operation="payment.initialise", key=key, params={"order_id": str(order_id)},
        body=None, fn=lambda: service.initialise_payment(db, principal.user.id, principal.user.email, order_id))


@router.post("/payments/{payment_id}/retry", response_model=PaymentOut)
async def retry_payment(payment_id: uuid.UUID, principal: Principal = Depends(customer_financial("payments.create_own", "payment_init")),
                  key: str = Depends(idempotency_key),
                  db: AsyncSession = Depends(get_db)):
    return await run_idempotent(
        actor_id=principal.user.id, operation="payment.retry", key=key, params={"payment_id": str(payment_id)},
        body=None, fn=lambda: service.retry_payment(db, principal.user.id, principal.user.email, payment_id))


@router.get("/payments/{payment_id}", response_model=PaymentOut)
async def get_payment(payment_id: uuid.UUID, refresh: bool = False,
                principal: Principal = Depends(require_permission("payments.read_own")), db: AsyncSession = Depends(get_db)):
    if refresh:
        await hit("payment_refresh", f"user:{principal.user.id}", 10, 60)  # provider calls are rate limited per user
    return await service.get_visible_payment(db, principal, payment_id, refresh=refresh)


@router.get("/me/payments", response_model=Page[PaymentOut])
async def my_payments(params: PageParams = Depends(), principal: Principal = Depends(require_permission("payments.read_own")),
                db: AsyncSession = Depends(get_db)):
    return await service.list_my_payments(db, principal.user.id, params)


@router.post("/payments/{payment_id}/refunds", status_code=201)
async def create_refund(payment_id: uuid.UUID, body: RefundIn, principal: Principal = Depends(staff_financial("refunds.create")),
                  key: str = Depends(idempotency_key), db: AsyncSession = Depends(get_db)):
    return await run_idempotent(
        actor_id=principal.user.id, operation="refund.create", key=key, params={"payment_id": str(payment_id)},
        body=body.model_dump(mode="json"),
        fn=lambda: service.request_refund(db, principal.user.id, payment_id, body.amount_kobo, body.reason,
                                          body.revoke_access))


# ============================================================================ webhooks
@webhook_router.post("/webhooks/paystack", include_in_schema=True)
async def paystack_webhook(request: Request, db: AsyncSession = Depends(get_db)) -> JSONResponse:
    raw = await request.body()
    if len(raw) > settings.MAX_WEBHOOK_BYTES:
        raise BadRequest("Payload too large.", code="PAYLOAD_TOO_LARGE")
    created = await service.accept_webhook(db, raw, request.headers.get("x-paystack-signature"))
    # Acknowledge only after durable acceptance (the event row + outbox row are committed).
    return JSONResponse({"status": "accepted" if created else "duplicate"}, status_code=200)


# ============================================================================ finance administration
@admin_router.post("/refunds")
async def decide_refund(body: RefundDecisionIn, principal: Principal = Depends(staff_financial("refunds.approve")),
                  key: str = Depends(idempotency_key), db: AsyncSession = Depends(get_db)):
    return await run_idempotent(
        actor_id=principal.user.id, operation="refund.decide", key=key, params={}, body=body.model_dump(mode="json"),
        fn=lambda: service.decide_refund(db, principal.user.id, body.refund_id, body.decision, body.note,
                                         is_owner=principal.is_super_admin))


@admin_router.get("/refunds", response_model=Page[RefundOut])
async def list_refunds(params: PageParams = Depends(), status: str | None = Query(None, pattern="^[A-Z_]{3,24}$"),
                 principal: Principal = Depends(require_permission("payments.read_all")), db: AsyncSession = Depends(get_db)):
    return await service.list_refunds(db, params, status)


@admin_router.get("/orders", response_model=Page[OrderOut])
async def admin_orders(params: PageParams = Depends(), status: str | None = Query(None, pattern="^[A-Z_]{3,24}$"),
                 reference: str | None = Query(None, max_length=40), user_id: uuid.UUID | None = None,
                 principal: Principal = Depends(require_permission("orders.read_all")), db: AsyncSession = Depends(get_db)):
    return await commerce.list_all_orders(db, params, status=status, reference=reference, user_id=user_id)


@admin_router.get("/orders/{order_id}")
async def admin_order_detail(order_id: uuid.UUID, principal: Principal = Depends(require_permission("orders.read_all")),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.order_financials(db, order_id)


@admin_router.get("/payments", response_model=Page[PaymentOut])
async def admin_payments(params: PageParams = Depends(), status: str | None = Query(None, pattern="^[A-Z_]{3,24}$"),
                   reference: str | None = Query(None, max_length=64), user_id: uuid.UUID | None = None,
                   principal: Principal = Depends(require_permission("payments.read_all")), db: AsyncSession = Depends(get_db)):
    return await service.list_payments(db, params, status=status, reference=reference, user_id=user_id)


@admin_router.get("/reconciliation", response_model=Page[CaseOut])
async def list_cases(params: PageParams = Depends(), status: Literal["OPEN", "RESOLVED"] | None = "OPEN",
               principal: Principal = Depends(require_permission("payments.reconcile")), db: AsyncSession = Depends(get_db)):
    return await service.list_cases(db, params, status)


@admin_router.post("/reconciliation/{case_id}/resolve")
async def resolve_case(case_id: uuid.UUID, body: ResolveIn, principal: Principal = Depends(staff_financial("payments.reconcile")),
                 key: str = Depends(idempotency_key), db: AsyncSession = Depends(get_db)):
    return await run_idempotent(
        actor_id=principal.user.id, operation="reconciliation.resolve", key=key, params={"case_id": str(case_id)},
        body=body.model_dump(mode="json"),
        fn=lambda: service.resolve_case(db, principal.user.id, case_id, body.action, body.note))


@admin_router.post("/reconciliation/run")
async def run_reconciliation(principal: Principal = Depends(staff_financial("payments.reconcile", step_up=False)),
                       db: AsyncSession = Depends(get_db)) -> dict[str, int]:
    return await service.run_reconciliation_as(db, principal.user.id)


@admin_router.get("/reports")
async def reports(days: int = Query(30, ge=1, le=366), principal: Principal = Depends(require_permission("reports.read")),
            db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.finance_report(db, days)


@admin_router.get("/discounts", response_model=list[DiscountOut])
async def list_discounts(principal: Principal = Depends(require_permission("discounts.manage")), db: AsyncSession = Depends(get_db)):
    return await commerce.list_discounts(db)


@admin_router.post("/discounts", response_model=DiscountOut, status_code=201)
async def create_discount(body: DiscountIn, principal: Principal = Depends(require_permission("discounts.manage")),
                    db: AsyncSession = Depends(get_db)):
    return await commerce.create_discount(db, principal.user.id, body.model_dump())


@admin_router.delete("/discounts/{discount_id}", status_code=204)
async def delete_discount(discount_id: uuid.UUID, principal: Principal = Depends(require_permission("discounts.manage")),
                    db: AsyncSession = Depends(get_db)) -> None:
    await commerce.delete_discount(db, principal.user.id, discount_id)


@admin_router.patch("/discounts/{discount_id}", response_model=DiscountOut)
async def update_discount(discount_id: uuid.UUID, body: DiscountUpdate,
                    principal: Principal = Depends(require_permission("discounts.manage")), db: AsyncSession = Depends(get_db)):
    return await commerce.update_discount(db, principal.user.id, discount_id, body.model_dump(exclude_unset=True))


# ============================================================================ resolution tools
@admin_router.get("/payments/{payment_id}", response_model=PaymentDetailOut)
async def admin_payment_detail(payment_id: uuid.UUID, principal: Principal = Depends(require_permission("payments.read_all")),
                         db: AsyncSession = Depends(get_db)):
    """Payment with its refunds, reconciliation cases and provider events."""
    return await service.payment_detail(db, payment_id)


@admin_router.post("/payments/{payment_id}/verify", response_model=VerifyOutcomeOut)
async def admin_verify_payment(payment_id: uuid.UUID,
                         principal: Principal = Depends(staff_financial("payments.reconcile", step_up=False)),
                         db: AsyncSession = Depends(get_db)):
    """Re-verify with Paystack now and apply the authoritative result (fulfils a paid order whose webhook was lost)."""
    await hit("admin_payment_verify", f"user:{principal.user.id}", 30, 60)
    return await service.admin_verify_payment(db, principal.user.id, payment_id)


@admin_router.get("/refunds/{refund_id}", response_model=RefundOut)
async def admin_get_refund(refund_id: uuid.UUID, principal: Principal = Depends(require_permission("payments.read_all")),
                     db: AsyncSession = Depends(get_db)):
    return await service.get_refund(db, refund_id)


@admin_router.post("/refunds/{refund_id}/sync", response_model=RefundSyncOut)
async def admin_sync_refund(refund_id: uuid.UUID,
                      principal: Principal = Depends(staff_financial("payments.reconcile", step_up=False)),
                      db: AsyncSession = Depends(get_db)):
    return await service.admin_sync_refund(db, principal.user.id, refund_id)


@admin_router.get("/reconciliation/{case_id}", response_model=CaseOut)
async def get_case(case_id: uuid.UUID, principal: Principal = Depends(require_permission("payments.reconcile")),
             db: AsyncSession = Depends(get_db)):
    return await service.get_case(db, case_id)


@admin_router.get("/webhooks", response_model=Page[WebhookEventOut])
async def list_webhooks(params: PageParams = Depends(),
                  status: Literal["RECEIVED", "PROCESSED", "IGNORED"] | None = None,
                  reference: str | None = Query(None, max_length=64),
                  event_type: str | None = Query(None, max_length=64, pattern="^[a-z_.]+$"),
                  principal: Principal = Depends(require_permission("payments.reconcile")), db: AsyncSession = Depends(get_db)):
    return await service.list_webhook_events(db, params, status=status, reference=reference, event_type=event_type)


@admin_router.get("/webhooks/{event_id}", response_model=WebhookEventOut)
async def get_webhook(event_id: uuid.UUID, principal: Principal = Depends(require_permission("payments.reconcile")),
                db: AsyncSession = Depends(get_db)):
    return await service.get_webhook_event(db, event_id)


@admin_router.post("/webhooks/{event_id}/reprocess", response_model=WebhookEventOut)
async def reprocess_webhook(event_id: uuid.UUID,
                      principal: Principal = Depends(staff_financial("payments.reconcile", step_up=False)),
                      db: AsyncSession = Depends(get_db)):
    return await service.reprocess_webhook_event(db, principal.user.id, event_id)


@admin_router.post("/orders/{order_id}/complete", response_model=OrderActionOut)
async def admin_complete_order(order_id: uuid.UUID, body: OrderCompleteIn,
                               principal: Principal = Depends(staff_financial("orders.manage", "payments.reconcile")),
                               db: AsyncSession = Depends(get_db)):
    """Complete a pending order: verify with Paystack first; with `manual`, record an offline payment (super admin)."""
    from app.modules.identity.permissions import SUPER_ADMIN

    allow_manual = SUPER_ADMIN in principal.roles
    return await service.admin_complete_order(db, principal.user.id, order_id, manual=body.manual, note=body.note,
                                              allow_manual=allow_manual)


@admin_router.post("/orders/{order_id}/grant-access", response_model=OrderActionOut)
async def admin_grant_order_access(order_id: uuid.UUID, body: OrderAccessIn,
                                   principal: Principal = Depends(staff_financial("entitlements.manage")),
                                   db: AsyncSession = Depends(get_db)):
    """Add the order's materials to the customer's library at no charge (the order stays unpaid)."""
    return await service.admin_grant_order_access(db, principal.user.id, order_id, body.note)


@admin_router.post("/orders/{order_id}/revoke-access", response_model=OrderActionOut)
async def admin_revoke_order_access(order_id: uuid.UUID, body: OrderAccessIn,
                                    principal: Principal = Depends(require_permission("entitlements.manage")),
                                    db: AsyncSession = Depends(get_db)):
    """Remove the order's materials from the customer's library."""
    return await service.admin_revoke_order_access(db, principal.user.id, order_id, body.note)


@admin_router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def admin_cancel_order(order_id: uuid.UUID, body: OrderCancelIn,
                       principal: Principal = Depends(require_permission("orders.manage")), db: AsyncSession = Depends(get_db)):
    """Cancel an unpaid order for a customer (paid orders are reversed with a refund)."""
    return await commerce.order_out(db, await commerce.admin_cancel_order(db, principal.user.id, order_id, body.reason))
