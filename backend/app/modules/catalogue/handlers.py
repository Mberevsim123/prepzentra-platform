"""File upload pipeline steps 5–7: malware scan → sanitisation → checksum (plan §14.1)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import sha256_hex
from app.core.time import utcnow
from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.integrations.pdf.tools import PdfRejected, sanitise
from app.integrations.scanning.scanner import get_scanner
from app.integrations.storage.provider import ObjectNotFound, get_storage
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


class ScanDeferred(Exception):
    """Inline processing ran out of time; the outbox worker will finish the job."""


async def scan_and_clean(db: AsyncSession, f: ProductFile, data: bytes, *, timeout: float = 120,
                         defer_on_timeout: bool = False) -> None:
    """Scan → sanitise (isolated) → re-scan → store the clean copy, leaving `f` READY or REJECTED.

    Transient failures (scanner unreachable, storage write) raise so the caller can retry. With `defer_on_timeout`, a
    sanitiser timeout raises ScanDeferred instead of rejecting the file, so a slow inline attempt never condemns a
    file the worker could still process with its longer budget."""
    storage = get_storage()
    if sha256_hex(data) != f.sha256:
        _reject(db, f, ScanStatus.ERROR, "quarantine object integrity check failed")
        return
    result = await get_scanner().scan(data)  # ScanError propagates → outbox retry with back-off
    if not result.clean:
        _reject(db, f, ScanStatus.INFECTED, f"{result.engine}: {result.detail}")
        return
    try:
        clean, pages, removed = await run_isolated(sanitise, data, timeout=max(1, int(timeout)))
    except IsolationError as exc:
        if defer_on_timeout and "timed out" in str(exc):
            raise ScanDeferred(str(exc)) from exc
        _reject(db, f, ScanStatus.ERROR, f"sanitisation failed: {exc}")
        return
    except PdfRejected as exc:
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
    from app.modules.catalogue.service import activate_owner_upload  # local: service imports this module

    await activate_owner_upload(db, f)


@handles("file.uploaded")
async def process_uploaded_file(db: AsyncSession, p: dict[str, Any], ev: OutboxEvent) -> None:
    f = await ProductFileRepository(db).get_for_update(uuid.UUID(p["file_id"]))
    if f is None or f.status != FileStatus.QUARANTINED:
        return  # idempotent: already processed (inline at upload time, or by an earlier attempt)
    try:
        data = await get_storage().get(f.object_key)
        await scan_and_clean(db, f, data)
    except ObjectNotFound:
        _reject(db, f, ScanStatus.ERROR, "The uploaded file is missing from storage. Upload it again.")
    except Exception:
        # `attempts` is incremented after the handler fails, so this is the last try: settle the file as failed
        # instead of leaving it "scanning" for ever, then let the event record the error too.
        if ev.attempts + 1 < settings.OUTBOX_MAX_ATTEMPTS:
            raise
        await db.rollback()
        f = await ProductFileRepository(db).get_for_update(uuid.UUID(p["file_id"]))
        if f is not None and f.status == FileStatus.QUARANTINED:
            _reject(db, f, ScanStatus.ERROR, "The file could not be scanned after several attempts. Upload it again.")
