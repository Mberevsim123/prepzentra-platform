"""Cart, discount and order business rules (plan §8.3–8.5). All prices are computed on the server."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deletion import refuse_if_used, usage
from app.core.exceptions import BadRequest, Conflict, NotFound
from app.core.schemas import PageParams
from app.core.text import plain_text
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.audit import service as audit
from app.modules.catalogue import service as catalogue
from app.modules.commerce.models import (
    ORDER_TRANSITIONS,
    Cart,
    CartItem,
    Discount,
    Order,
    OrderItem,
    OrderStatus,
)
from app.modules.commerce.repository import CartRepository, DiscountRepository, OrderRepository
from app.modules.commerce.schemas import (
    CartItemOut,
    CartOut,
    OrderItemOut,
    OrderOut,
    OrderSubscriptionOut,
)
from app.modules.fulfilment import service as fulfilment

MIN_CHARGE_KOBO = catalogue.MIN_PUBLISHED_PRICE_KOBO
MAX_CART_ITEMS = 50


def transition_order(order: Order, new_status: str) -> None:
    if new_status not in ORDER_TRANSITIONS.get(order.status, set()):
        raise Conflict(f"Order cannot move from {order.status} to {new_status}.", code="INVALID_ORDER_TRANSITION")
    order.status = new_status


async def _has_active_payment(db: AsyncSession, order_id: uuid.UUID) -> bool:
    from app.modules.payments import (
        service as payments,  # payments → commerce at import time; this edge is lazy
    )

    return await payments.has_active_payment(db, order_id)


# ------------------------------------------------------------------------------------------- cart
async def get_active_cart(db: AsyncSession, user_id: uuid.UUID, *, lock: bool = False, create: bool = True) -> Cart | None:
    repo = CartRepository(db)
    cart = await repo.active_for_user(user_id, lock=lock)
    if cart is None and create:
        try:
            async with db.begin_nested():
                cart = repo.add(Cart(user_id=user_id, status="ACTIVE"))
            await db.commit()
        except IntegrityError:  # concurrent first request created it (partial unique index)
            await db.rollback()
            cart = await repo.active_for_user(user_id, lock=lock)
    return cart


def _available(p: Any) -> bool:
    return catalogue.is_sellable(p)


async def add_item(db: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID) -> Cart:
    p = (await catalogue.get_products(db, [product_id])).get(product_id)
    if not _available(p):
        raise NotFound("Product not available.", code="PRODUCT_UNAVAILABLE")
    if await fulfilment.owned_product_ids(db, user_id, [product_id]):
        raise Conflict("You already own this product.", code="ALREADY_OWNED")
    repo = CartRepository(db)
    cart = await get_active_cart(db, user_id, lock=True)
    existing = await repo.item_for_product(cart.id, product_id)
    if existing is None:
        if await repo.item_count(cart.id) >= MAX_CART_ITEMS:
            raise Conflict("Cart item limit reached.", code="CART_FULL")
        db.add(CartItem(cart_id=cart.id, product_id=product_id))
    else:
        existing.saved_for_later = False
    cart.updated_at = utcnow()
    await db.commit()
    return cart


async def _owned_item(db: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID) -> tuple[Cart, CartItem]:
    cart = await get_active_cart(db, user_id, lock=True)
    item = await CartRepository(db).item(item_id)
    if item is None or item.cart_id != cart.id:
        raise NotFound("Cart item not found.")
    return cart, item


async def update_item(db: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID, saved_for_later: bool) -> Cart:
    cart, item = await _owned_item(db, user_id, item_id)
    item.saved_for_later = saved_for_later
    await db.commit()
    return cart


async def remove_item(db: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID) -> Cart:
    cart, item = await _owned_item(db, user_id, item_id)
    await db.delete(item)
    await db.commit()
    return cart


async def set_discount(db: AsyncSession, user: Any, code: str | None) -> Cart:
    cart = await get_active_cart(db, user.id, lock=True)
    if code:
        d = await DiscountRepository(db).by_code(code.upper())
        if d is None:
            raise NotFound("Discount code not found.", code="DISCOUNT_INVALID")
        subtotal = sum(p.price_kobo for _, p in await _cart_products(db, cart) if _available(p))
        problem = await discount_problem(db, d, user.id, subtotal)
        if problem:
            raise Conflict(problem, code="DISCOUNT_INVALID")
        cart.discount_code = d.code
    else:
        cart.discount_code = None
    await db.commit()
    return cart


# ------------------------------------------------------------------------------------------- pricing
async def discount_problem(db: AsyncSession, d: Discount, user_id: uuid.UUID, subtotal_kobo: int) -> str | None:
    now = utcnow()
    if d.status != "ACTIVE":
        return "This discount code is not active."
    if d.starts_at and d.starts_at > now:
        return "This discount code is not active yet."
    if d.ends_at and d.ends_at <= now:
        return "This discount code has expired."
    if d.max_redemptions is not None and d.redemptions_count >= d.max_redemptions:
        return "This discount code has been fully redeemed."
    if subtotal_kobo < d.min_subtotal_kobo:
        return "Your cart does not meet the minimum spend for this code."
    if await DiscountRepository(db).user_usage(d.id, user_id) >= d.per_user_limit:
        return "You have already used this discount code."
    return None


@dataclass
class PricedLine:
    product: Any
    unit_price_kobo: int
    discount_kobo: int


@dataclass
class Pricing:
    lines: list[PricedLine]
    subtotal_kobo: int
    discount_kobo: int

    @property
    def total_kobo(self) -> int:
        return self.subtotal_kobo - self.discount_kobo


async def price_lines(db: AsyncSession | None, products: list[Any], discount: Any | None) -> Pricing:
    """Pure pricing over duck-typed products (price_kobo, category_id); `db` only resolves category scopes."""
    subtotal = sum(p.price_kobo for p in products)
    lines = [PricedLine(p, p.price_kobo, 0) for p in products]
    if discount is None or not products:
        return Pricing(lines, subtotal, 0)
    eligible = lines
    if discount.category_id:
        cats = set(await catalogue.category_descendants(db, discount.category_id))
        eligible = [ln for ln in lines if ln.product.category_id in cats]
    base = sum(ln.unit_price_kobo for ln in eligible)
    amount = base * discount.value // 100 if discount.kind == "PERCENT" else min(discount.value, base)
    if discount.max_discount_kobo is not None:
        amount = min(amount, discount.max_discount_kobo)
    amount = max(0, min(amount, subtotal - MIN_CHARGE_KOBO))  # never below the minimum chargeable amount
    # Allocate the discount across eligible lines (largest remainder), never exceeding a line's price.
    if amount and base:
        shares = [(ln, amount * ln.unit_price_kobo // base) for ln in eligible]
        remainder = amount - sum(s for _, s in shares)
        for ln, s in shares:
            ln.discount_kobo = s
        for ln in sorted(eligible, key=lambda x: -x.unit_price_kobo):
            if remainder <= 0:
                break
            if ln.discount_kobo < ln.unit_price_kobo:
                ln.discount_kobo += 1
                remainder -= 1
    return Pricing(lines, subtotal, sum(ln.discount_kobo for ln in lines))


async def _cart_products(db: AsyncSession, cart: Cart, include_saved: bool = False) -> list[tuple[CartItem, Any]]:
    items = [i for i in await CartRepository(db).items(cart.id) if include_saved or not i.saved_for_later]
    products = await catalogue.get_products(db, (i.product_id for i in items))  # one query for the whole cart
    return [(i, products.get(i.product_id)) for i in items]


async def cart_out(db: AsyncSession, cart: Cart, user_id: uuid.UUID) -> CartOut:
    rows = await _cart_products(db, cart, include_saved=True)
    active = [p for i, p in rows if not i.saved_for_later and _available(p)]
    discount, discount_error = None, None
    if cart.discount_code:
        discount = await DiscountRepository(db).by_code(cart.discount_code)
        if discount is not None:
            discount_error = await discount_problem(db, discount, user_id, sum(p.price_kobo for p in active))
            if discount_error:
                discount = None
    pricing = await price_lines(db, active, discount)
    per_product = {ln.product.id: ln.discount_kobo for ln in pricing.lines}
    items = [CartItemOut(id=i.id, product_id=i.product_id, title=p.title if p else "Unavailable product",
                         slug=p.slug if p else "", unit_price_kobo=p.price_kobo if p else 0,
                         discount_kobo=per_product.get(i.product_id, 0), saved_for_later=i.saved_for_later,
                         available=_available(p), file_ready=bool(p and p.current_file_id)) for i, p in rows]
    return CartOut(id=cart.id, items=items, discount_code=cart.discount_code, discount_error=discount_error,
                   subtotal_kobo=pricing.subtotal_kobo, discount_kobo=pricing.discount_kobo,
                   total_kobo=pricing.total_kobo, currency=settings.CURRENCY)


# ------------------------------------------------------------------------------------------- checkout
ORDER_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I: easy to read out and type


async def _order_reference(db: AsyncSession) -> str:
    """PZ and 6 random letters/digits, 8 characters in all (e.g. PZ7K3M9Q): ~1 billion combinations, checked for
    uniqueness here and enforced by the unique index."""
    import secrets

    for _ in range(12):
        ref = "PZ" + "".join(secrets.choice(ORDER_REF_ALPHABET) for _ in range(6))
        if not await db.scalar(select(Order.id).where(Order.order_reference == ref)):
            return ref
    raise Conflict("Please try again.", code="REFERENCE_UNAVAILABLE")


async def checkout(db: AsyncSession, user: Any, expected_total_kobo: int | None) -> Order:
    cart = await get_active_cart(db, user.id, lock=True, create=False)
    if cart is None:
        raise BadRequest("Your cart is empty.", code="CART_EMPTY")
    rows = [i for i in await CartRepository(db).items(cart.id) if not i.saved_for_later]
    if not rows:
        raise BadRequest("Your cart is empty.", code="CART_EMPTY")
    # Lock product rows so price/status cannot change mid-checkout.
    products = await catalogue.lock_products(db, [i.product_id for i in rows])
    unavailable = [str(p.id) for p in products if not _available(p)]
    if unavailable or len(products) != len(rows):
        raise Conflict("Some items are no longer available.", code="PRODUCTS_UNAVAILABLE", details=unavailable)
    owned = await fulfilment.owned_product_ids(db, user.id, (p.id for p in products))
    if owned:
        raise Conflict("You already own some of these items.", code="ALREADY_OWNED", details=sorted(map(str, owned)))
    discounts = DiscountRepository(db)
    discount = None
    subtotal = sum(p.price_kobo for p in products)
    if cart.discount_code:
        discount = await discounts.by_code(cart.discount_code, lock=True)
        problem = "Discount code not found." if discount is None else await discount_problem(db, discount, user.id, subtotal)
        if problem:
            raise Conflict(f"The discount code can no longer be applied: {problem}", code="DISCOUNT_INVALID")
    pricing = await price_lines(db, products, discount)
    if expected_total_kobo is not None and expected_total_kobo != pricing.total_kobo:
        raise Conflict("Prices changed since you last viewed your cart.", code="PRICE_CHANGED",
                       details={"total_kobo": pricing.total_kobo})
    applied = discount if discount and pricing.discount_kobo else None
    orders = OrderRepository(db)
    order = await orders.add_and_flush(Order(
        user_id=user.id, order_reference=await _order_reference(db), status=OrderStatus.PENDING_PAYMENT,
        subtotal_kobo=pricing.subtotal_kobo, discount_kobo=pricing.discount_kobo, total_kobo=pricing.total_kobo,
        currency=settings.CURRENCY, discount_id=applied.id if applied else None,
        discount_code_snapshot=applied.code if applied else None, buyer_email_snapshot=user.email,
        buyer_name_snapshot=user.full_name, expires_at=utcnow() + timedelta(minutes=settings.ORDER_PAYMENT_WINDOW_MINUTES)))
    for ln in pricing.lines:
        orders.add_item(OrderItem(order_id=order.id, product_id=ln.product.id, file_version_id=ln.product.current_file_id,
                                  product_title_snapshot=ln.product.title, product_slug_snapshot=ln.product.slug,
                                  unit_price_kobo=ln.unit_price_kobo, discount_kobo=ln.discount_kobo))
    if applied:
        applied.redemptions_count += 1  # CHECK constraint guards max_redemptions under concurrency
        discounts.add_redemption(applied.id, user.id, order.id)
    cart.status = "CHECKED_OUT"
    await emit(db, "order.created", {"order_id": order.id, "user_id": user.id, "order_reference": order.order_reference,
                               "total_kobo": order.total_kobo}, dedupe_key=f"order.created:{order.id}")
    audit.record(db, action="commerce.checkout", actor_id=user.id, resource_type="order", resource_id=order.id,
                 details={"total_kobo": order.total_kobo, "items": len(pricing.lines)})
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise Conflict("Checkout could not be completed; please retry.", code="CHECKOUT_CONFLICT") from exc
    return order


async def create_subscription_order(db: AsyncSession, user: Any, price_kobo: int, plan_id: uuid.UUID) -> Order:
    """An unpaid subscription order. It never carries PDF items or discount codes; the caller adds its terms and
    commits."""
    order = await OrderRepository(db).add_and_flush(Order(
        user_id=user.id, sale_kind="EXAM_SUBSCRIPTION", order_reference=await _order_reference(db),
        status=OrderStatus.PENDING_PAYMENT, subtotal_kobo=price_kobo, discount_kobo=0, total_kobo=price_kobo,
        currency=settings.CURRENCY, buyer_email_snapshot=user.email, buyer_name_snapshot=user.full_name,
        expires_at=utcnow() + timedelta(minutes=settings.ORDER_PAYMENT_WINDOW_MINUTES)))
    await emit(db, "order.created", {"order_id": order.id, "user_id": user.id, "order_reference": order.order_reference,
                                     "total_kobo": order.total_kobo, "sale_kind": order.sale_kind},
               dedupe_key=f"order.created:{order.id}")
    audit.record(db, action="commerce.subscription_checkout", actor_id=user.id, resource_type="order",
                 resource_id=order.id, details={"total_kobo": order.total_kobo, "plan_id": str(plan_id)})
    return order


async def release_discount(db: AsyncSession, order: Order) -> None:
    repo = DiscountRepository(db)
    red = await repo.redemption_for_order(order.id)
    if red is not None and red.status == "RESERVED":
        red.status = "RELEASED"
        d = await repo.get_for_update(red.discount_id)
        d.redemptions_count = max(0, d.redemptions_count - 1)


async def consume_discount(db: AsyncSession, order: Order) -> None:
    repo = DiscountRepository(db)
    red = await repo.redemption_for_order(order.id)
    if red is None:
        return
    if red.status == "RELEASED":  # late settlement after expiry: re-count the redemption
        (await repo.get_for_update(red.discount_id)).redemptions_count += 1
    red.status = "CONSUMED"


async def _cancel(db: AsyncSession, order: Order, actor_id: uuid.UUID, reason: str | None) -> Order:
    if await _has_active_payment(db, order.id):
        raise Conflict("A payment for this order is in progress.", code="PAYMENT_IN_PROGRESS")
    transition_order(order, OrderStatus.CANCELLED)
    order.cancelled_at = utcnow()
    await release_discount(db, order)
    audit.record(db, action="commerce.order_cancelled", actor_id=actor_id, resource_type="order", resource_id=order.id,
                 details={"reason": reason} if reason else None)
    await db.commit()
    return order


async def cancel_order(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
    order = await OrderRepository(db).owned_for_update(order_id, user_id)
    if order is None:
        raise NotFound("Order not found.")
    return await _cancel(db, order, user_id, None)


async def admin_cancel_order(db: AsyncSession, actor_id: uuid.UUID, order_id: uuid.UUID, reason: str) -> Order:
    """Staff cancel an unpaid order on the customer's behalf (paid orders are reversed by refund, never here)."""
    order = await OrderRepository(db).get_for_update(order_id)
    if order is None:
        raise NotFound("Order not found.")
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise Conflict("Only orders awaiting payment can be cancelled; use a refund for paid orders.",
                       code="ORDER_NOT_CANCELLABLE", details={"status": order.status})
    return await _cancel(db, order, actor_id, plain_text(reason))


async def expire_orders(db: AsyncSession) -> int:
    """Scheduled: expire unpaid orders past their payment window with no in-flight payment."""
    n = 0
    for order in await OrderRepository(db).expired_pending_for_update(utcnow()):
        if await _has_active_payment(db, order.id):
            continue
        transition_order(order, OrderStatus.EXPIRED)
        await release_discount(db, order)
        n += 1
    await db.commit()
    return n


# ------------------------------------------------------------------------------------------- orders: reads / public API
async def orders_out(db: AsyncSession, orders: Sequence[Order]) -> list[OrderOut]:
    items = await OrderRepository(db).items_by_order(o.id for o in orders)  # one query per page
    subscribed = [o.id for o in orders if o.sale_kind == "EXAM_SUBSCRIPTION"]
    lines = {}
    if subscribed:
        from app.modules.subscriptions.access import order_lines  # subscriptions → commerce at import time

        lines = await order_lines(db, subscribed)
    out = []
    for o in orders:
        dto = OrderOut.model_validate(o)
        dto.items = [OrderItemOut.model_validate(i) for i in items.get(o.id, [])]
        if o.id in lines:
            dto.subscription = OrderSubscriptionOut.model_validate(lines[o.id])
        out.append(dto)
    return out


async def order_out(db: AsyncSession, order: Order) -> OrderOut:
    return (await orders_out(db, [order]))[0]


async def list_my_orders(db: AsyncSession, user_id: uuid.UUID, params: PageParams) -> dict[str, Any]:
    repo = OrderRepository(db)
    return await repo.page(repo.user_stmt(user_id), params, lambda rows: orders_out(db, rows))


async def list_all_orders(db: AsyncSession, params: PageParams, *, status: str | None, reference: str | None,
                    user_id: uuid.UUID | None) -> dict[str, Any]:
    repo = OrderRepository(db)
    return await repo.page(repo.admin_stmt(status=status, reference=reference, user_id=user_id), params,
                     lambda rows: orders_out(db, rows))


async def get_owned_order(db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID, *, read_all: bool = False) -> Order:
    order = await OrderRepository(db).get(order_id)
    if order is None or (order.user_id != user_id and not read_all):
        raise NotFound("Order not found.")  # no existence leak across accounts
    return order


async def get_order(db: AsyncSession, order_id: uuid.UUID, *, lock: bool = False) -> Order | None:
    repo = OrderRepository(db)
    return await repo.get_for_update(order_id) if lock else await repo.get(order_id)


async def lock_owned_order(db: AsyncSession, order_id: uuid.UUID, user_id: uuid.UUID) -> Order | None:
    return await OrderRepository(db).owned_for_update(order_id, user_id)


async def order_items(db: AsyncSession, order_id: uuid.UUID) -> list[OrderItem]:
    return await OrderRepository(db).items(order_id)


async def order_references(db: AsyncSession, order_ids: Any) -> dict[uuid.UUID, str]:
    return await OrderRepository(db).references(order_ids)


async def order_status_counts(db: AsyncSession, since: Any) -> dict[str, int]:
    return await OrderRepository(db).status_counts_since(since)


async def sales_breakdown(db: AsyncSession, since: Any) -> dict[str, list[dict[str, Any]]]:
    repo = OrderRepository(db)
    return {"top_products": await repo.sales_by_product_since(since), "by_category": await repo.sales_by_category_since(since)}


async def orders_for_export(db: AsyncSession, user_id: uuid.UUID) -> list[Order]:
    return await OrderRepository(db).for_user(user_id)


def serialise(model: Any) -> dict[str, Any]:
    return model.model_dump(mode="json")


# ------------------------------------------------------------------------------------------- discounts (admin)
async def list_discounts(db: AsyncSession) -> list[Discount]:
    return await DiscountRepository(db).ordered()


async def create_discount(db: AsyncSession, actor_id: uuid.UUID, data: dict[str, Any]) -> Discount:
    if data.get("category_id") and not await catalogue.category_descendants(db, data["category_id"]):
        raise NotFound("Category not found.", code="REFERENCE_NOT_FOUND")
    data = {**data, "code": data["code"].upper(), "description": plain_text(data.get("description"))}
    repo = DiscountRepository(db)
    if await repo.by_code(data["code"]) is not None:
        raise Conflict("Discount code already exists.", code="DISCOUNT_EXISTS")
    d = await repo.add_and_flush(Discount(**data, created_by=actor_id))
    audit.record(db, action="commerce.discount_created", actor_id=actor_id, resource_type="discount",
                 resource_id=d.id, details={"code": d.code, "kind": d.kind, "value": d.value})
    await db.commit()
    return d


async def delete_discount(db: AsyncSession, actor_id: uuid.UUID, discount_id: uuid.UUID) -> None:
    d = await DiscountRepository(db).get_for_update(discount_id)
    if d is None:
        raise NotFound("Discount not found.")
    refuse_if_used("discount code", await usage(db, {
        "orders": ("SELECT count(*) FROM orders WHERE discount_id = :id", {"id": d.id}),
        "redemptions": ("SELECT count(*) FROM discount_redemptions WHERE discount_id = :id", {"id": d.id}),
    }), "Codes that have been used are kept for order records. Switch it off (set it to inactive) instead.")
    audit.record(db, action="commerce.discount_deleted", actor_id=actor_id, resource_type="discount", resource_id=d.id,
                 details={"code": d.code})
    await db.delete(d)
    await db.commit()


async def update_discount(db: AsyncSession, actor_id: uuid.UUID, discount_id: uuid.UUID, changes: dict[str, Any]) -> Discount:
    d = await DiscountRepository(db).get_for_update(discount_id)
    if d is None:
        raise NotFound("Discount not found.")
    if "description" in changes:
        changes = {**changes, "description": plain_text(changes["description"])}
    for k, v in changes.items():
        setattr(d, k, v)
    audit.record(db, action="commerce.discount_updated", actor_id=actor_id, resource_type="discount",
                 resource_id=d.id, details={k: (v.isoformat() if hasattr(v, "isoformat") else v)
                                            for k, v in changes.items()})
    await db.commit()
    return d
