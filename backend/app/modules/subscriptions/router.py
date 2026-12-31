"""Candidate subscription routes. Payment uses the ordinary `POST /orders/{id}/payments`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.rate_limit import rate_limit
from app.core.schemas import Page, PageParams
from app.modules.commerce import service as commerce
from app.modules.commerce.schemas import OrderOut
from app.modules.payments.guards import customer_financial
from app.modules.payments.idempotency import idempotency_key, run_idempotent
from app.modules.subscriptions import access
from app.modules.subscriptions.schemas import (
    ExamAccessOut,
    SubscriptionCheckoutIn,
    SubscriptionOfferOut,
    SubscriptionOut,
    SubscriptionQuoteOut,
)

router = APIRouter(tags=["examination subscriptions"])

own_orders = require_permission("orders.read_own")


@router.get("/exam-subscription-plans", response_model=list[SubscriptionOfferOut],
            dependencies=[Depends(rate_limit("exam_subscription_plans", 300, 60))])
async def list_offers(db: AsyncSession = Depends(get_db)):
    return await access.list_offers(db)


@router.get("/me/exam-subscriptions/quote", response_model=SubscriptionQuoteOut)
async def quote(plan_id: uuid.UUID, principal: Principal = Depends(own_orders), db: AsyncSession = Depends(get_db)):
    return await access.quote(db, principal.user.id, plan_id)


@router.post("/exam-subscriptions/checkout", response_model=OrderOut, status_code=201)
async def checkout(
    body: SubscriptionCheckoutIn,
    principal: Principal = Depends(customer_financial("cart.manage_own", "checkout")),
    key: str = Depends(idempotency_key),
    db: AsyncSession = Depends(get_db),
):
    async def op():
        order = await access.checkout(db, principal.user, body.plan_id, body.expected_price_kobo)
        return 201, commerce.serialise(await commerce.order_out(db, order))

    return await run_idempotent(actor_id=principal.user.id, operation="subscription.checkout", key=key, params={},
                                body=body.model_dump(mode="json"), fn=op)


@router.get("/me/exam-subscriptions", response_model=Page[SubscriptionOut])
async def my_subscriptions(
    params: PageParams = Depends(), principal: Principal = Depends(own_orders), db: AsyncSession = Depends(get_db)
):
    return await access.list_subscriptions(db, params, principal.user.id)


@router.get("/me/exam-access", response_model=list[ExamAccessOut])
async def my_access(principal: Principal = Depends(own_orders), db: AsyncSession = Depends(get_db)):
    return await access.my_access(db, principal.user.id)
