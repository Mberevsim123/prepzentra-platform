"""File upload pipeline steps 5–7: malware scan → sanitisation → checksum (plan §14.1)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import sha256_hex
from app.core.time import utcnow
from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.integrations.pdf.tools import PdfRejected, sanitise
from app.integrations.scanning.scanner import get_scanner
from app.integrations.storage.provider import get_storage
from app.modules.audit import service as audit
from app.modules.catalogue.models import FileStatus, ProductFile, ScanStatus
from app.modules.catalogue.repository import ProductFileRepository
from app.workers.isolation import IsolationError, run_isolated

log = get_logger(__name__)


def _reject(db: AsyncSession, f: ProductFile, scan_status: str, detail: str) -> None:
    f.scan_status = scan_status
    f.status = FileStatus.REJECTED
    f.scan_detail = detail[:500]
    f.processed_at = utcnow()
    log.warning("file_upload_rejected", file_id=str(f.id), reason=detail[:200])
    audit.record(db, action="catalogue.file_rejected", outcome="REJECTED", resource_type="product_file", resource_id=f.id,
                 details={"reason": detail[:200], "scan_status": scan_status})


@handles("file.uploaded")
async def process_uploaded_file(db: AsyncSession, p: dict[str, Any], ev: OutboxEvent) -> None:
    f = await ProductFileRepository(db).get_for_update(uuid.UUID(p["file_id"]))
    if f is None or f.status != FileStatus.QUARANTINED:
        return  # idempotent
    storage = get_storage()
    data = await storage.get(f.object_key)
    if sha256_hex(data) != f.sha256:
        _reject(db, f, ScanStatus.ERROR, "quarantine object integrity check failed")
        return
    result = await get_scanner().scan(data)  # ScanError propagates → outbox retry with back-off
    if not result.clean:
        _reject(db, f, ScanStatus.INFECTED, f"{result.engine}: {result.detail}")
        return
    try:
        clean, pages, removed = await run_isolated(sanitise, data)
    except (PdfRejected, IsolationError) as exc:
        _reject(db, f, ScanStatus.ERROR, f"sanitisation failed: {exc}")
        return
    rescan = await get_scanner().scan(clean)
    if not rescan.clean:
        _reject(db, f, ScanStatus.INFECTED, f"post-sanitisation {rescan.engine}: {rescan.detail}")
        return
    key = f"clean/products/{f.product_id}/{f.id}.pdf"
    await storage.put(key, clean, "application/pdf")
    f.clean_object_key = key
    f.clean_sha256 = sha256_hex(clean)
    f.page_count = pages
    f.scan_status = ScanStatus.CLEAN
    f.scan_detail = f"{result.engine}: {result.detail}" + (f"; removed {len(removed)} active elements" if removed else "")
    f.status = FileStatus.READY
    f.processed_at = utcnow()
    audit.record(db, action="catalogue.file_processed", resource_type="product_file", resource_id=f.id,
                 details={"pages": pages, "removed": removed[:20], "clean_sha256": f.clean_sha256})
