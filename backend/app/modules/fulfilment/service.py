"""Purchase entitlements, watermarking, download grants and redemption (plan §14)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import Conflict, Forbidden, NotFound
from app.core.schemas import PageParams
from app.core.security import generate_token, hash_token, sha256_hex
from app.core.time import utcnow
from app.events.outbox import emit
from app.integrations.pdf.tools import watermark
from app.integrations.storage.provider import get_storage
from app.modules.audit import service as audit
from app.modules.catalogue import service as catalogue
from app.modules.fulfilment.models import DownloadEvent, DownloadGrant, Entitlement, EntitlementStatus
from app.modules.fulfilment.repository import DownloadEventRepository, EntitlementRepository, GrantRepository
from app.modules.fulfilment.schemas import DownloadEventOut, EntitlementAdminOut, EntitlementOut
from app.modules.identity import service as identity
from app.workers.isolation import run_isolated

MAX_DOWNLOAD_LIMIT = 100  # same ceiling as products.download_limit (CHECK 1–100)


async def _order_references(db: AsyncSession, order_ids: Any) -> dict[uuid.UUID, str]:
    from app.modules.commerce import service as commerce  # commerce ↔ fulfilment: resolved at call time

    return await commerce.order_references(db, order_ids)


# ----------------------------------------------------------------------------------------- entitlements
async def create_entitlements(db: AsyncSession, order: Any, items: Sequence[Any]) -> list[Entitlement]:
    """One entitlement per purchased order item, enforced by UNIQUE(order_item_id)."""
    # Serialize with file publication so a payment and the first PDF cannot miss each other.
    products = {p.id: p for p in await catalogue.lock_products(db, [i.product_id for i in items])}
    repo = EntitlementRepository(db)
    out = []
    for item in items:
        if item.file_version_id is None:
            item.file_version_id = products[item.product_id].current_file_id
        limit = products[item.product_id].download_limit or settings.DEFAULT_DOWNLOAD_LIMIT
        out.append(await repo.insert_if_absent(dict(
            id=uuid.uuid4(), order_item_id=item.id, order_id=order.id, user_id=order.user_id,
            product_id=item.product_id, file_version_id=item.file_version_id, status=EntitlementStatus.ACTIVE,
            download_limit=limit, used_count=0, watermark_status="PENDING", created_at=utcnow())))
    return out


async def attach_published_file(db: AsyncSession, product_id: uuid.UUID, file_id: uuid.UUID) -> None:
    """Assign the first published file to paid orders that are still waiting for one."""
    from app.modules.commerce.models import OrderItem

    pending = (await db.scalars(select(Entitlement).where(
        Entitlement.product_id == product_id, Entitlement.file_version_id.is_(None),
    ).order_by(Entitlement.id).with_for_update())).all()
    if pending:
        await db.execute(update(OrderItem).where(
            OrderItem.id.in_([entitlement.order_item_id for entitlement in pending]),
            OrderItem.file_version_id.is_(None),
        ).values(file_version_id=file_id))
    for entitlement in pending:
        entitlement.file_version_id = file_id
        if entitlement.status == EntitlementStatus.ACTIVE:
            await emit(db, "entitlement.created", {"entitlement_id": entitlement.id, "order_id": entitlement.order_id,
                                                  "user_id": entitlement.user_id},
                       dedupe_key=f"entitlement.created:{entitlement.id}")


async def owned_product_ids(db: AsyncSession, user_id: uuid.UUID, product_ids: Any) -> set[uuid.UUID]:
    return await EntitlementRepository(db).owned_product_ids(user_id, product_ids)


async def revoke_order_entitlements(db: AsyncSession, order_id: uuid.UUID, reason: str) -> int:
    ents = await EntitlementRepository(db).active_for_order_for_update(order_id)
    for e in ents:
        e.status = EntitlementStatus.REVOKED
        e.revoked_at = utcnow()
        e.revoke_reason = reason[:200]
    return len(ents)


async def set_entitlement_status(db: AsyncSession, actor_id: uuid.UUID, entitlement_id: uuid.UUID, status: str,
                           reason: str) -> Entitlement:
    e = await EntitlementRepository(db).get_for_update(entitlement_id)
    if e is None:
        raise NotFound("Entitlement not found.")
    e.status = status
    e.revoked_at = utcnow() if status == EntitlementStatus.REVOKED else None
    e.revoke_reason = reason[:200] if status == EntitlementStatus.REVOKED else None
    if status == EntitlementStatus.ACTIVE and e.file_version_id and e.watermark_status == "PENDING":
        await emit(db, "entitlement.created", {"entitlement_id": e.id, "order_id": e.order_id, "user_id": e.user_id},
                   dedupe_key=f"entitlement.restored:{uuid.uuid4()}")
    audit.record(db, action="fulfilment.entitlement_revoked" if status == EntitlementStatus.REVOKED
                 else "fulfilment.entitlement_restored", actor_id=actor_id, resource_type="entitlement",
                 resource_id=e.id, details={"reason": reason})
    await db.commit()
    return e


async def entitlements_out(db: AsyncSession, ents: Sequence[Entitlement]) -> list[EntitlementOut]:
    products = await catalogue.get_products(db, (e.product_id for e in ents))
    files = await catalogue.get_files(db, (e.file_version_id for e in ents))
    refs = await _order_references(db, (e.order_id for e in ents))
    return [EntitlementOut(
        id=str(e.id), product_id=str(e.product_id), title=products[e.product_id].title,
        slug=products[e.product_id].slug, order_id=str(e.order_id), order_reference=refs[e.order_id],
        file_version=files[e.file_version_id].version if e.file_version_id in files else None,
        status=e.status, download_limit=e.download_limit,
        downloads_used=e.used_count, downloads_remaining=max(e.download_limit - e.used_count, 0),
        ready=e.watermark_status == "READY" and e.status == EntitlementStatus.ACTIVE,
        created_at=e.created_at.isoformat()) for e in ents]


async def list_my_entitlements(db: AsyncSession, user_id: uuid.UUID, params: PageParams) -> dict[str, Any]:
    repo = EntitlementRepository(db)
    return await repo.page(repo.for_user_stmt(user_id), params, lambda rows: entitlements_out(db, rows))


async def entitlements_for_export(db: AsyncSession, user_id: uuid.UUID) -> list[Entitlement]:
    return await EntitlementRepository(db).for_user(user_id)


async def entitlements_admin_out(db: AsyncSession, ents: Sequence[Entitlement]) -> list[EntitlementAdminOut]:
    return [EntitlementAdminOut(**base.model_dump(), user_id=str(e.user_id), watermark_status=e.watermark_status,
                                revoke_reason=e.revoke_reason)
            for base, e in zip(await entitlements_out(db, ents), ents, strict=True)]


async def list_entitlements(db: AsyncSession, params: PageParams, **filters: Any) -> dict[str, Any]:
    repo = EntitlementRepository(db)
    return await repo.page(repo.admin_stmt(**filters), params, lambda rows: entitlements_admin_out(db, rows))


async def get_entitlement_admin(db: AsyncSession, entitlement_id: uuid.UUID) -> EntitlementAdminOut:
    e = await EntitlementRepository(db).get(entitlement_id)
    if e is None:
        raise NotFound("Entitlement not found.")
    return (await entitlements_admin_out(db, [e]))[0]


async def grant_extra_downloads(db: AsyncSession, actor_id: uuid.UUID, entitlement_id: uuid.UUID, additional: int,
                          reason: str) -> EntitlementAdminOut:
    """Support remedy for a customer who used up their downloads (lost file, broken device…)."""
    e = await EntitlementRepository(db).get_for_update(entitlement_id)
    if e is None:
        raise NotFound("Entitlement not found.")
    if e.status != EntitlementStatus.ACTIVE:
        raise Conflict("Access to this purchase is revoked; restore it first.", code="ENTITLEMENT_REVOKED")
    new_limit = min(e.download_limit + additional, MAX_DOWNLOAD_LIMIT)
    if new_limit == e.download_limit:
        raise Conflict(f"The download limit is already at the maximum ({MAX_DOWNLOAD_LIMIT}).", code="LIMIT_AT_MAXIMUM")
    old, e.download_limit = e.download_limit, new_limit
    audit.record(db, action="fulfilment.downloads_granted", actor_id=actor_id, resource_type="entitlement",
                 resource_id=e.id, details={"from": old, "to": new_limit, "reason": reason})
    await db.commit()
    return (await entitlements_admin_out(db, [e]))[0]


async def regenerate_watermark(db: AsyncSession, actor_id: uuid.UUID, entitlement_id: uuid.UUID) -> EntitlementAdminOut:
    """Rebuild the buyer's personalised copy (failed or corrupted watermarking). Runs in the worker."""
    e = await EntitlementRepository(db).get_for_update(entitlement_id)
    if e is None:
        raise NotFound("Entitlement not found.")
    if e.status != EntitlementStatus.ACTIVE:
        raise Conflict("Access to this purchase is revoked.", code="ENTITLEMENT_REVOKED")
    if e.file_version_id is None:
        raise Conflict("The material is still being prepared.", code="FILE_NOT_READY")
    e.watermark_status = "PENDING"
    await emit(db, "entitlement.created", {"entitlement_id": e.id, "order_id": e.order_id, "user_id": e.user_id},
         dedupe_key=f"entitlement.rewatermark:{uuid.uuid4()}")
    audit.record(db, action="fulfilment.watermark_regenerated", actor_id=actor_id, resource_type="entitlement",
                 resource_id=e.id)
    await db.commit()
    return (await entitlements_admin_out(db, [e]))[0]


async def pending_watermark_count(db: AsyncSession) -> int:
    return await EntitlementRepository(db).count_pending_watermarks()


# ----------------------------------------------------------------------------------------- watermarking
async def prepare_entitlement_file(db: AsyncSession, entitlement_id: uuid.UUID) -> None:
    """Worker: produce the buyer's personalised, watermarked copy in private storage."""
    repo = EntitlementRepository(db)
    e = await repo.get_for_update(entitlement_id)
    if e is None or e.watermark_status == "READY" or e.file_version_id is None or e.status != EntitlementStatus.ACTIVE:
        return
    f = (await catalogue.get_files(db, [e.file_version_id]))[e.file_version_id]
    order_reference = (await _order_references(db, [e.order_id]))[e.order_id]
    buyer = await identity.get_contact(db, e.user_id)
    source = await get_storage().get(f.clean_object_key)
    if f.clean_sha256 and sha256_hex(source) != f.clean_sha256:
        raise RuntimeError("clean file integrity check failed")
    lines = [f"Licensed to {buyer.email}", f"Order {order_reference}", f"Buyer {str(e.user_id)[:8]}",
             "PrepZendra — personal use only"]
    marked = await run_isolated(watermark, source, lines, {"/PrepZendraOrder": order_reference,
                                                     "/PrepZendraBuyer": str(e.user_id)})
    key = f"fulfilment/{e.user_id}/{e.id}.pdf"
    await get_storage().put(key, marked, "application/pdf")
    e.watermarked_object_key = key
    e.watermark_sha256 = sha256_hex(marked)
    e.watermark_status = "READY"
    await db.flush()
    if await repo.pending_watermarks(e.order_id) == 0:
        await emit(db, "download.available", {"order_id": e.order_id, "user_id": e.user_id,
                                        "order_reference": order_reference},
             dedupe_key=f"download.available:{e.order_id}")


# ----------------------------------------------------------------------------------------- grants
@dataclass
class IssuedGrant:
    grant: DownloadGrant
    token: str


def _event(db: AsyncSession, event: str, *, user_id: uuid.UUID | None, entitlement_id: uuid.UUID | None,
           grant_id: uuid.UUID | None = None, detail: str | None = None, ip: str | None = None, ua: str | None = None) -> None:
    DownloadEventRepository(db).add(DownloadEvent(event=event, user_id=user_id, entitlement_id=entitlement_id,
                                                  grant_id=grant_id, detail=detail, ip_address=ip,
                                                  user_agent=(ua or "")[:300] or None))


async def issue_grant(db: AsyncSession, user_id: uuid.UUID, entitlement_id: uuid.UUID, ip: str | None, ua: str | None) -> IssuedGrant:
    repo = EntitlementRepository(db)
    if not await repo.reserve_download(entitlement_id, user_id):
        await db.rollback()
        e = await repo.get(entitlement_id)
        if e is None or e.user_id != user_id:
            raise NotFound("Entitlement not found.")
        if e.status != EntitlementStatus.ACTIVE:
            reason, err = "revoked", Forbidden("Access to this purchase has been revoked.", code="ENTITLEMENT_REVOKED")
        elif e.watermark_status != "READY":
            reason, err = "preparing", Conflict("Your file is still being prepared.", code="FILE_PREPARING",
                                                headers={"Retry-After": "15"})
        else:
            reason, err = "quota", Conflict("Download limit reached for this purchase.", code="DOWNLOAD_LIMIT_REACHED")
        _event(db, "DENIED", user_id=user_id, entitlement_id=e.id, detail=reason, ip=ip, ua=ua)
        await db.commit()
        raise err
    token = generate_token()
    grant = await GrantRepository(db).add_and_flush(DownloadGrant(
        entitlement_id=entitlement_id, user_id=user_id, token_hash=hash_token(token),
        expires_at=utcnow() + timedelta(seconds=settings.DOWNLOAD_GRANT_SECONDS)))
    _event(db, "GRANT_ISSUED", user_id=user_id, entitlement_id=entitlement_id, grant_id=grant.id, ip=ip, ua=ua)
    await db.commit()
    return IssuedGrant(grant=grant, token=token)


@dataclass
class Redemption:
    object_key: str
    filename: str
    sha256: str | None


async def redeem(db: AsyncSession, user_id: uuid.UUID, token: str, ip: str | None, ua: str | None) -> Redemption:
    grant = await GrantRepository(db).by_token_hash_for_update(hash_token(token))
    if grant is None or grant.user_id != user_id:
        _event(db, "DENIED", user_id=user_id, entitlement_id=None, detail="invalid_token", ip=ip, ua=ua)
        await db.commit()
        raise NotFound("Download link is invalid.", code="INVALID_GRANT")
    if grant.used_at is not None:
        _event(db, "DENIED", user_id=user_id, entitlement_id=grant.entitlement_id, grant_id=grant.id, detail="replay",
               ip=ip, ua=ua)
        await db.commit()
        raise Conflict("This download link has already been used.", code="GRANT_ALREADY_USED")
    if grant.expires_at <= utcnow():
        _event(db, "DENIED", user_id=user_id, entitlement_id=grant.entitlement_id, grant_id=grant.id, detail="expired",
               ip=ip, ua=ua)
        await db.commit()
        raise Conflict("This download link has expired.", code="GRANT_EXPIRED")
    e = await EntitlementRepository(db).get(grant.entitlement_id)
    if e.status != EntitlementStatus.ACTIVE or not e.watermarked_object_key:
        _event(db, "DENIED", user_id=user_id, entitlement_id=e.id, grant_id=grant.id, detail="revoked", ip=ip, ua=ua)
        await db.commit()
        raise Forbidden("Access to this purchase has been revoked.", code="ENTITLEMENT_REVOKED")
    grant.used_at = utcnow()  # strict single use, enforced under row lock
    _event(db, "REDEEMED", user_id=user_id, entitlement_id=e.id, grant_id=grant.id, ip=ip, ua=ua)
    slug = (await catalogue.get_products(db, [e.product_id]))[e.product_id].slug
    await db.commit()
    return Redemption(object_key=e.watermarked_object_key, filename=f"{slug}.pdf", sha256=e.watermark_sha256)


async def release_expired_grants(db: AsyncSession) -> int:
    """Scheduled: return quota for grants that expired unused."""
    ent_ids = await GrantRepository(db).close_expired_unused(utcnow())
    repo = EntitlementRepository(db)
    for ent_id in ent_ids:
        await repo.release_download(ent_id)
        _event(db, "GRANT_EXPIRED", user_id=None, entitlement_id=ent_id, detail="quota released")
    await db.commit()
    return len(ent_ids)


async def list_download_events(db: AsyncSession, params: PageParams, *, user_id: uuid.UUID | None,
                         event: str | None) -> dict[str, Any]:
    repo = DownloadEventRepository(db)
    return await repo.page(repo.stmt(user_id=user_id, event=event), params, lambda rows: [DownloadEventOut(
        id=str(d.id), event=d.event, user_id=str(d.user_id) if d.user_id else None,
        entitlement_id=str(d.entitlement_id) if d.entitlement_id else None, detail=d.detail,
        ip_address=d.ip_address, created_at=d.created_at.isoformat()) for d in rows])
