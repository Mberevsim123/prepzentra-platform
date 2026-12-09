"""Cross-module administrative views. Composition only: every query is delegated to the owning module's service,
and each section is included only when the caller holds that module's read permission (least privilege)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schemas import PageParams
from app.modules.administration.schemas import CustomerOverviewOut, DashboardOut


def _first_page(size: int = 10) -> PageParams:
    return PageParams(page=1, page_size=size)


async def customer_overview(db: AsyncSession, principal: Any, user_id: uuid.UUID) -> CustomerOverviewOut:
    from app.modules.commerce import service as commerce
    from app.modules.fulfilment import service as fulfilment
    from app.modules.identity import service as identity
    from app.modules.operations import service as operations
    from app.modules.payments import service as payments
    from app.modules.receipts import service as receipts

    out = CustomerOverviewOut(user=await identity.user_out(db, await identity.get_user(db, user_id)))
    if principal.has("orders.read_all"):
        out.orders = await commerce.list_all_orders(db, _first_page(), status=None, reference=None, user_id=user_id)
    if principal.has("payments.read_all"):
        out.payments = await payments.list_payments(db, _first_page(), status=None, reference=None, user_id=user_id)
    if principal.has("entitlements.read"):
        out.entitlements = await fulfilment.list_entitlements(db, _first_page(), user_id=user_id, order_id=None,
                                                        product_id=None, status=None, watermark_status=None)
    if principal.has("receipts.read_all"):
        out.receipts = await receipts.list_receipts(db, _first_page(), user_id=user_id, order_id=None,
                                              generation_status=None, receipt_number=None)
    if principal.has("support.manage"):
        out.support_requests = await operations.list_support_requests(db, _first_page(), None, user_id=user_id)
    return out


async def dashboard(db: AsyncSession, principal: Any) -> DashboardOut:
    from app.events import outbox
    from app.modules.catalogue import service as catalogue
    from app.modules.fulfilment import service as fulfilment
    from app.modules.notifications import service as notifications
    from app.modules.operations import service as operations
    from app.modules.payments import service as payments
    from app.modules.receipts import service as receipts

    out = DashboardOut()
    if principal.has("products.read"):
        out.materials = await catalogue.review_counts(db)
    if principal.has("payments.reconcile"):
        out.finance = await payments.work_queue_counts(db)
        if principal.has("receipts.read_all"):
            out.finance["receipts_not_generated"] = await receipts.pending_receipt_count(db)
    if principal.has("entitlements.read"):
        out.fulfilment = {"watermarks_pending": await fulfilment.pending_watermark_count(db)}
    if principal.has("support.manage"):
        out.support = {"open_requests": await operations.open_support_count(db)}
        if principal.has("notifications.read"):
            out.support["failed_email_deliveries"] = await notifications.failed_delivery_count(db)
    if principal.has("operations.manage"):
        counts = await outbox.status_counts(db)
        out.operations = {"outbox_failed": counts["FAILED"], "outbox_pending": counts["PENDING"]}
    return out
