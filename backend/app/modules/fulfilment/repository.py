"""Fulfilment data access: entitlements, download grants and download events."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import Select, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.repository import Repository
from app.modules.fulfilment.models import DownloadEvent, DownloadGrant, Entitlement, EntitlementStatus


class EntitlementRepository(Repository[Entitlement]):
    model = Entitlement

    async def insert_if_absent(self, values: dict[str, Any]) -> Entitlement:
        """UNIQUE(order_item_id) makes entitlement creation idempotent under retries."""
        await self.db.execute(insert(Entitlement).values(**values).on_conflict_do_nothing(index_elements=["order_item_id"]))
        return await self.db.scalar(select(Entitlement).where(Entitlement.order_item_id == values["order_item_id"]))

    async def active_for_order_for_update(self, order_id: uuid.UUID) -> list[Entitlement]:
        return await self.all(select(Entitlement).where(Entitlement.order_id == order_id,
                                                  Entitlement.status == EntitlementStatus.ACTIVE).with_for_update())

    async def owned_product_ids(self, user_id: uuid.UUID, product_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
        ids = set(product_ids)
        if not ids:
            return set()
        return set(await self.db.scalars(select(Entitlement.product_id).where(
            Entitlement.user_id == user_id, Entitlement.product_id.in_(ids),
            Entitlement.status == EntitlementStatus.ACTIVE)))

    async def reserve_download(self, entitlement_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Atomic quota reservation: one conditional UPDATE (plan §14.3)."""
        return (await self.db.execute(
            update(Entitlement)
            .where(Entitlement.id == entitlement_id, Entitlement.user_id == user_id,
                   Entitlement.status == EntitlementStatus.ACTIVE, Entitlement.watermark_status == "READY",
                   Entitlement.used_count < Entitlement.download_limit)
            .values(used_count=Entitlement.used_count + 1)
            .returning(Entitlement.id)
        )).scalar_one_or_none() is not None

    async def release_download(self, entitlement_id: uuid.UUID) -> None:
        await self.db.execute(update(Entitlement).where(Entitlement.id == entitlement_id, Entitlement.used_count > 0)
                        .values(used_count=Entitlement.used_count - 1))

    async def pending_watermarks(self, order_id: uuid.UUID) -> int:
        return await self.db.scalar(select(func.count()).select_from(Entitlement).where(
            Entitlement.order_id == order_id, Entitlement.watermark_status != "READY",
            Entitlement.status == EntitlementStatus.ACTIVE)) or 0

    def for_user_stmt(self, user_id: uuid.UUID) -> Select:
        return select(Entitlement).where(Entitlement.user_id == user_id).order_by(Entitlement.created_at.desc())

    async def for_user(self, user_id: uuid.UUID) -> list[Entitlement]:
        return await self.all(select(Entitlement).where(Entitlement.user_id == user_id))


    def admin_stmt(self, *, user_id: uuid.UUID | None, order_id: uuid.UUID | None, product_id: uuid.UUID | None,
                   status: str | None, watermark_status: str | None, awaiting_file: bool | None = None) -> Select:
        stmt = select(Entitlement)
        for col, value in ((Entitlement.user_id, user_id), (Entitlement.order_id, order_id),
                           (Entitlement.product_id, product_id), (Entitlement.status, status),
                           (Entitlement.watermark_status, watermark_status)):
            if value is not None:
                stmt = stmt.where(col == value)
        if awaiting_file is not None:
            stmt = stmt.where(Entitlement.file_version_id.is_(None) if awaiting_file
                              else Entitlement.file_version_id.is_not(None))
        return stmt.order_by(Entitlement.created_at.desc())

    async def count_pending_watermarks(self) -> int:
        return await self.db.scalar(select(func.count()).select_from(Entitlement).where(
            Entitlement.watermark_status == "PENDING", Entitlement.status == EntitlementStatus.ACTIVE)) or 0


class GrantRepository(Repository[DownloadGrant]):
    model = DownloadGrant

    async def by_token_hash_for_update(self, token_hash: str) -> DownloadGrant | None:
        return await self.db.scalar(select(DownloadGrant).where(DownloadGrant.token_hash == token_hash).with_for_update())

    async def close_expired_unused(self, now: datetime) -> list[uuid.UUID]:
        """Mark expired, unused grants closed and return their entitlement ids (each released exactly once)."""
        return list((await self.db.execute(
            update(DownloadGrant)
            .where(DownloadGrant.used_at.is_(None), DownloadGrant.expires_at < now)
            .values(used_at=DownloadGrant.expires_at)
            .returning(DownloadGrant.entitlement_id)
        )).scalars())


class DownloadEventRepository(Repository[DownloadEvent]):
    model = DownloadEvent

    def stmt(self, *, user_id: uuid.UUID | None, event: str | None) -> Select:
        stmt = select(DownloadEvent)
        if user_id:
            stmt = stmt.where(DownloadEvent.user_id == user_id)
        if event:
            stmt = stmt.where(DownloadEvent.event == event)
        return stmt.order_by(DownloadEvent.created_at.desc())
