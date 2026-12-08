"""PDF quarantine and trusted offline processing.

Files are never marked clean from an HTTP request. Processing must execute in a
separately isolated worker with a trusted scanner and sanitizer installed.
"""

import hashlib
import os
import uuid

from sqlalchemy.orm import Session

from app.integrations.malware_scanning import clamav, sanitizer
from app.integrations.storage.quarantine import LocalQuarantine, StorageUnavailable
from app.modules.catalogue import service as catalogue
from app.modules.catalogue.files import repository
from app.modules.catalogue.models import Product
from app.modules.identity.errors import IdentityError
from app.modules.identity.policies import require_permission
from app.modules.identity.service import RequestContext, audit, current_session

MAX_PDF_SIZE = 10 * 1024 * 1024


def storage() -> LocalQuarantine:
    return LocalQuarantine(os.environ.get("PREPZENTRA_QUARANTINE_DIR", ""))


def authorize_upload(context: RequestContext, db: Session) -> uuid.UUID:
    session, actor = current_session(context, db)
    require_permission(db, session, "catalogue.edit")
    return actor.id


def intake(
    data: bytes, product_id: uuid.UUID, actor_id: uuid.UUID, context: RequestContext, db: Session
):
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_SIZE:
        raise IdentityError(422, "Invalid PDF")
    try:
        quarantine = storage()
        key = quarantine.create(data)
    except StorageUnavailable:
        raise IdentityError(503, "Quarantine storage unavailable") from None
    try:
        entry = catalogue.create_file(
            db, product_id, key, hashlib.sha256(data).hexdigest(), len(data)
        )
        audit(db, context, "file_quarantined", actor_id, target=str(entry.id))
        repository.commit(db)
    except Exception:
        repository.rollback(db)
        try:
            quarantine.delete(key)
        except StorageUnavailable:
            pass
        raise
    return {"id": str(entry.id), "product_id": str(entry.product_id), "scan_status": "pending"}


def process_quarantined_file(file_id: uuid.UUID, db: Session) -> str:
    """Trusted worker entry point; returns persisted scan status.

    A scanner or sanitizer error is recorded as failed, never clean. Output is
    written under a new key and rescanned before the DB row refers to it.
    """
    initial = catalogue.get_file(db, file_id, lock=False)
    catalogue.require_item(db, Product, initial.product_id, lock=True)
    entry = catalogue.get_file(db, file_id, lock=True)
    if not entry:
        raise ValueError("File not found")
    if entry.scan_status not in ("pending", "failed"):
        raise ValueError("File is not awaiting processing")
    original_key = entry.object_key
    new_key = None
    status = "failed"
    output = b""
    try:
        quarantine = storage()
        data = quarantine.read(original_key, MAX_PDF_SIZE)
        if hashlib.sha256(data).hexdigest() != entry.sha256 or not data.startswith(b"%PDF-"):
            raise StorageUnavailable("Quarantined file verification failed")
        status = clamav.scan(data, os.environ.get("PREPZENTRA_CLAMAV_SOCKET", ""))
        if status == "clean":
            status = "failed"
            output = sanitizer.sanitize(
                data, os.environ.get("PREPZENTRA_PDF_SANITIZER", ""), MAX_PDF_SIZE
            )
            status = clamav.scan(output, os.environ.get("PREPZENTRA_CLAMAV_SOCKET", ""))
            if status == "clean":
                new_key = quarantine.create(output)
    except (StorageUnavailable, clamav.ScannerUnavailable, sanitizer.SanitizerUnavailable):
        status = "failed"
    try:
        catalogue.set_file_scan_result(
            db,
            file_id,
            status,
            status == "clean" and new_key is not None,
            hashlib.sha256(output).hexdigest() if new_key else entry.sha256,
            len(output) if new_key else entry.size_bytes,
            object_key=new_key,
        )
        audit(
            db,
            RequestContext(request_id="file-worker"),
            "file_scan",
            target=str(file_id),
            outcome=status,
        )
        repository.commit(db)
    except Exception:
        repository.rollback(db)
        if new_key:
            try:
                quarantine.delete(new_key)
            except StorageUnavailable:
                pass
        raise
    # Original remains quarantined for forensic retention; lifecycle policy is pending.
    return status


def process_next_pending(db: Session) -> bool:
    """Process one pending file, or return false when the queue is empty."""
    file_id = repository.pending_file_id(db)
    if file_id is None:
        repository.rollback(db)
        return False
    process_quarantined_file(file_id, db)
    return True


def retry_failed(file_id: uuid.UUID, context: RequestContext, db: Session):
    actor_id = authorize_upload(context, db)
    entry = catalogue.retry_failed_file(db, file_id)
    audit(db, context, "file_retry_requested", actor_id, target=str(file_id))
    repository.commit(db)
    return {"id": str(entry.id), "scan_status": entry.scan_status}


def authorize_inspection(context: RequestContext, db: Session) -> None:
    session, _actor = current_session(context, db)
    try:
        require_permission(db, session, "catalogue.edit")
    except IdentityError as error:
        if error.status_code != 403:
            raise
        require_permission(db, session, "catalogue.publish")


def list_metadata(product_id: uuid.UUID, offset: int, limit: int, context: RequestContext, db: Session):
    authorize_inspection(context, db)
    catalogue.require_item(db, Product, product_id)
    return repository.list_files(db, product_id, offset, limit)


def get_metadata(file_id: uuid.UUID, context: RequestContext, db: Session):
    authorize_inspection(context, db)
    return catalogue.get_file(db, file_id, lock=False)
