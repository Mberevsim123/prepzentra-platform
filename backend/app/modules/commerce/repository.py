"""Cart, discount and order data access."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import Select, func, select

from app.core.repository import Repository
from app.modules.commerce.models import (
    Cart,
    CartItem,
    Discount,
    DiscountRedemption,
    Order,
    OrderItem,
    OrderStatus,
)


class CartRepository(Repository[Cart]):
    model = Cart

    async def active_for_user(self, user_id: uuid.UUID, *, lock: bool = False) -> Cart | None:
        stmt = select(Cart).where(Cart.user_id == user_id, Cart.status == "ACTIVE")
        return await self.db.scalar(stmt.with_for_update() if lock else stmt)

    async def items(self, cart_id: uuid.UUID) -> list[CartItem]:
        return list(await self.db.scalars(select(CartItem).where(CartItem.cart_id == cart_id).order_by(CartItem.created_at)))

    async def item(self, item_id: uuid.UUID) -> CartItem | None:
        return await self.db.get(CartItem, item_id)

    async def item_for_product(self, cart_id: uuid.UUID, product_id: uuid.UUID) -> CartItem | None:
        return await self.db.scalar(select(CartItem).where(CartItem.cart_id == cart_id, CartItem.product_id == product_id))

    async def item_count(self, cart_id: uuid.UUID) -> int:
        return await self.db.scalar(select(func.count()).select_from(CartItem).where(CartItem.cart_id == cart_id)) or 0


class DiscountRepository(Repository[Discount]):
    model = Discount

    async def by_code(self, code: str, *, lock: bool = False) -> Discount | None:
        stmt = select(Discount).where(Discount.code == code)
        return await self.db.scalar(stmt.with_for_update() if lock else stmt)

    async def ordered(self) -> list[Discount]:
        return await self.all(select(Discount).order_by(Discount.created_at.desc()))

    async def user_usage(self, discount_id: uuid.UUID, user_id: uuid.UUID) -> int:
        return await self.db.scalar(select(func.count()).select_from(DiscountRedemption).where(
            DiscountRedemption.discount_id == discount_id, DiscountRedemption.user_id == user_id,
            DiscountRedemption.status.in_(("RESERVED", "CONSUMED")))) or 0

    async def redemption_for_order(self, order_id: uuid.UUID) -> DiscountRedemption | None:
        return await self.db.scalar(select(DiscountRedemption).where(DiscountRedemption.order_id == order_id)
                              .with_for_update())

    def add_redemption(self, discount_id: uuid.UUID, user_id: uuid.UUID, order_id: uuid.UUID) -> None:
        self.db.add(DiscountRedemption(discount_id=discount_id, user_id=user_id, order_id=order_id, status="RESERVED"))


class OrderRepository(Repository[Order]):
    model = Order

    async def owned_for_update(self, order_id: uuid.UUID, user_id: uuid.UUID) -> Order | None:
        return await self.db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user_id).with_for_update())

    async def items(self, order_id: uuid.UUID) -> list[OrderItem]:
        return list(await self.db.scalars(select(OrderItem).where(OrderItem.order_id == order_id)))

    async def items_by_order(self, order_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, list[OrderItem]]:
        ids = set(order_ids)
        out: dict[uuid.UUID, list[OrderItem]] = defaultdict(list)
        if ids:
            for item in await self.db.scalars(select(OrderItem).where(OrderItem.order_id.in_(ids))):
                out[item.order_id].append(item)
        return out

    def add_item(self, item: OrderItem) -> None:
        self.db.add(item)

    async def references(self, order_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
        ids = set(order_ids)
        if not ids:
            return {}
        return dict((await self.db.execute(select(Order.id, Order.order_reference).where(Order.id.in_(ids)))).all())

    def user_stmt(self, user_id: uuid.UUID) -> Select:
        return select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc())

    def admin_stmt(self, *, status: str | None, reference: str | None, user_id: uuid.UUID | None) -> Select:
        stmt = select(Order)
        if status:
            stmt = stmt.where(Order.status == status)
        if reference:
            stmt = stmt.where(Order.order_reference == reference)
        if user_id:
            stmt = stmt.where(Order.user_id == user_id)
        return stmt.order_by(Order.created_at.desc())

    async def expired_pending_for_update(self, now: datetime, limit: int = 500) -> list[Order]:
        return await self.all(select(Order).where(Order.status == OrderStatus.PENDING_PAYMENT, Order.expires_at < now)
                        .with_for_update(skip_locked=True).limit(limit))

    async def status_counts_since(self, since: datetime) -> dict[str, int]:
        return dict((await self.db.execute(select(Order.status, func.count()).where(Order.created_at >= since)
                                    .group_by(Order.status))).all())

    async def for_user(self, user_id: uuid.UUID) -> list[Order]:
        return await self.all(select(Order).where(Order.user_id == user_id))
