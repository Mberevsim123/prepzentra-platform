from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.schemas import Page, PageParams
from app.modules.commerce import service
from app.modules.commerce.schemas import (
    CartItemIn,
    CartItemUpdate,
    CartOut,
    CheckoutIn,
    DiscountApplyIn,
    OrderOut,
)
from app.modules.payments.guards import customer_financial
from app.modules.payments.idempotency import idempotency_key, run_idempotent

router = APIRouter(tags=["commerce"])

cart_guard = require_permission("cart.manage_own")


@router.get("/cart", response_model=CartOut)
async def get_cart(principal: Principal = Depends(cart_guard), db: AsyncSession = Depends(get_db)) -> CartOut:
    return await service.cart_out(db, await service.get_active_cart(db, principal.user.id), principal.user.id)


@router.post("/cart/items", response_model=CartOut, status_code=201)
async def add_cart_item(body: CartItemIn, principal: Principal = Depends(cart_guard), db: AsyncSession = Depends(get_db)) -> CartOut:
    cart = await service.add_item(db, principal.user.id, body.product_id)
    return await service.cart_out(db, cart, principal.user.id)


@router.patch("/cart/items/{item_id}", response_model=CartOut)
async def update_cart_item(item_id: uuid.UUID, body: CartItemUpdate, principal: Principal = Depends(cart_guard),
                     db: AsyncSession = Depends(get_db)) -> CartOut:
    return await service.cart_out(db, await service.update_item(db, principal.user.id, item_id, body.saved_for_later), principal.user.id)


@router.delete("/cart/items/{item_id}", response_model=CartOut)
async def delete_cart_item(item_id: uuid.UUID, principal: Principal = Depends(cart_guard), db: AsyncSession = Depends(get_db)) -> CartOut:
    return await service.cart_out(db, await service.remove_item(db, principal.user.id, item_id), principal.user.id)


@router.put("/cart/discount", response_model=CartOut)
async def apply_discount(body: DiscountApplyIn, principal: Principal = Depends(cart_guard), db: AsyncSession = Depends(get_db)) -> CartOut:
    return await service.cart_out(db, await service.set_discount(db, principal.user, body.code), principal.user.id)


@router.delete("/cart/discount", response_model=CartOut)
async def remove_discount(principal: Principal = Depends(cart_guard), db: AsyncSession = Depends(get_db)) -> CartOut:
    return await service.cart_out(db, await service.set_discount(db, principal.user, None), principal.user.id)


@router.post("/checkout", response_model=OrderOut, status_code=201,
             responses={409: {"description": "Conflict (idempotency, availability, price change)"}})
async def checkout(body: CheckoutIn | None = None, principal: Principal = Depends(customer_financial("cart.manage_own", "checkout")),
             key: str = Depends(idempotency_key),
             db: AsyncSession = Depends(get_db)):
    body = body or CheckoutIn()

    async def op():
        order = await service.checkout(db, principal.user, body.expected_total_kobo)
        return 201, service.serialise(await service.order_out(db, order))

    return await run_idempotent(actor_id=principal.user.id, operation="checkout", key=key, params={},
                          body=body.model_dump(mode="json"), fn=op)


@router.get("/me/orders", response_model=Page[OrderOut])
async def my_orders(params: PageParams = Depends(), principal: Principal = Depends(require_permission("orders.read_own")),
              db: AsyncSession = Depends(get_db)):
    return await service.list_my_orders(db, principal.user.id, params)


@router.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(order_id: uuid.UUID, principal: Principal = Depends(require_permission("orders.read_own")),
              db: AsyncSession = Depends(get_db)):
    order = await service.get_owned_order(db, principal.user.id, order_id, read_all=principal.has("orders.read_all"))
    return await service.order_out(db, order)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: uuid.UUID, principal: Principal = Depends(customer_financial("orders.read_own", "order_cancel")),
                 key: str = Depends(idempotency_key),
                 db: AsyncSession = Depends(get_db)):
    async def op():
        return 200, service.serialise(await service.order_out(db, await service.cancel_order(db, principal.user.id, order_id)))

    return await run_idempotent(actor_id=principal.user.id, operation="order.cancel", key=key,
                          params={"order_id": str(order_id)}, body=None, fn=op)
