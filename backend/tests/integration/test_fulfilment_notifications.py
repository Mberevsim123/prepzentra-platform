from __future__ import annotations

import io
import json
import re
import uuid
from datetime import timedelta

import pytest
from pypdf import PdfReader
from sqlalchemy import func, select, text

from app.core.config import settings
from app.core.time import utcnow
from app.events.models import OutboxEvent
from app.integrations.pdf.tools import render_receipt, sanitise
from app.integrations.scanning.scanner import EICAR
from app.modules.catalogue.models import ProductFile
from app.modules.fulfilment import service as fulfilment
from app.modules.fulfilment.models import DownloadEvent, Entitlement
from app.modules.notifications.models import Notification
from app.modules.notifications.router import sign_email_webhook
from tests.db import SessionLocal, emit_event, run, run_db
from tests.factories import make_pdf, upload
from tests.finance import catalogue, pay
from tests.helpers import API, drain, make_customer, make_staff


def _entitlement(c):
    items = c.get("/me/entitlements").json()["items"]
    assert items, "no entitlements"
    return items[0]


def _download(c, ent_id):
    g = c.post(f"/entitlements/{ent_id}/grants")
    assert g.status_code == 201, g.text
    return c.post("/downloads/redeem", {"token": g.json()["token"]})


# ------------------------------------------------------------------ upload pipeline
def test_file_pipeline_rejects_malware(client):
    editor = make_staff(client, ["editor"])
    p = editor.post("/admin/products", {"title": "Infected", "price_kobo": 100000}).json()
    r = upload(editor, p["id"], make_pdf(extra=b"% " + EICAR))
    assert r.status_code == 202
    drain()
    f = editor.get(f"/admin/files/{r.json()['id']}").json()
    assert f["status"] == "REJECTED" and f["scan_status"] == "INFECTED" and "Eicar" in f["scan_detail"]


def test_file_pipeline_sanitises_active_content(client):
    editor = make_staff(client, ["editor"])
    p = editor.post("/admin/products", {"title": "Scripted", "price_kobo": 100000}).json()
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject

    w = PdfWriter(clone_from=io.BytesIO(make_pdf(2)))
    js = DictionaryObject({NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(2)")})
    w.pages[0][NameObject("/AA")] = DictionaryObject({NameObject("/O"): js})
    w._root_object[NameObject("/OpenAction")] = DictionaryObject(
        {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(1)")})
    buf = io.BytesIO()
    w.write(buf)
    r = upload(editor, p["id"], buf.getvalue())
    drain()
    f = editor.get(f"/admin/files/{r.json()['id']}").json()
    assert f["status"] == "READY" and f["scan_status"] == "CLEAN" and f["page_count"] == 2
    assert f["clean_sha256"] != f["sha256"] and "removed" in f["scan_detail"]
    from app.integrations.storage.provider import get_storage

    with SessionLocal() as db:
        key = db.get(ProductFile, uuid.UUID(r.json()["id"])).clean_object_key
    clean = run(get_storage().get(key))
    assert b"/JavaScript" not in clean and b"/OpenAction" not in clean


def test_file_pipeline_rejects_unparseable_pdf(client):
    editor = make_staff(client, ["editor"])
    p = editor.post("/admin/products", {"title": "Broken", "price_kobo": 100000}).json()
    r = upload(editor, p["id"], b"%PDF-1.7\n garbage garbage \n%%EOF")
    drain()
    assert editor.get(f"/admin/files/{r.json()['id']}").json()["status"] == "REJECTED"


def test_sanitise_unit():
    clean, pages, removed = sanitise(make_pdf(3))
    assert pages == 3 and clean.startswith(b"%PDF")


# ------------------------------------------------------------------ entitlements & downloads
def test_download_flow_with_watermark(client, mail):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    assert ent["ready"] and ent["downloads_remaining"] == settings.DEFAULT_DOWNLOAD_LIMIT
    r = _download(c, ent["id"])
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store, private"
    reader = PdfReader(io.BytesIO(r.content))
    text_out = "".join(pg.extract_text() for pg in reader.pages)
    assert c.email in text_out and re.search(r"Order PZ[A-HJ-NP-Z2-9]{6}\b", text_out)
    assert reader.metadata.get("/PrepZendraBuyer") == str(c.user_id)
    assert _entitlement(c)["downloads_used"] == 1
    assert any("ready to download" in m.subject.lower() for m in mail.outbox)


def test_grant_single_use_and_ownership(client):
    (p,) = catalogue(client)
    c, other = make_customer(client), make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    token = c.post(f"/entitlements/{ent['id']}/grants").json()["token"]
    assert other.post("/downloads/redeem", {"token": token}).status_code == 404  # bound to buyer
    assert other.post(f"/entitlements/{ent['id']}/grants").status_code == 404
    assert c.post("/downloads/redeem", {"token": token}).status_code == 200
    r = c.post("/downloads/redeem", {"token": token})
    assert r.status_code == 409 and r.json()["error"]["code"] == "GRANT_ALREADY_USED"
    assert client.post(API + "/downloads/redeem", json={"token": token}).status_code == 401
    with SessionLocal() as db:
        events = {e for (e,) in db.execute(select(DownloadEvent.event))}
    assert {"GRANT_ISSUED", "REDEEMED", "DENIED"} <= events


def test_grant_expiry_and_quota_release(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    token = c.post(f"/entitlements/{ent['id']}/grants").json()["token"]
    assert _entitlement(c)["downloads_used"] == 1
    with SessionLocal() as db:
        db.execute(text("UPDATE download_grants SET expires_at = now() - interval '1 second'"))
        db.commit()
    assert c.post("/downloads/redeem", {"token": token}).json()["error"]["code"] == "GRANT_EXPIRED"
    assert run_db(fulfilment.release_expired_grants) == 1
    assert _entitlement(c)["downloads_used"] == 0


def test_download_quota_enforced(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    with SessionLocal() as db:
        db.execute(text("UPDATE entitlements SET download_limit = 2"))
        db.commit()
    assert _download(c, ent["id"]).status_code == 200
    assert _download(c, ent["id"]).status_code == 200
    r = c.post(f"/entitlements/{ent['id']}/grants")
    assert r.status_code == 409 and r.json()["error"]["code"] == "DOWNLOAD_LIMIT_REACHED"


def test_concurrent_grant_quota_is_atomic(client):
    from tests.concurrency.test_financial_concurrency import _client, _parallel

    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    with SessionLocal() as db:
        db.execute(text("UPDATE entitlements SET download_limit = 3"))
        db.commit()
    results = _parallel(10, lambda i: _client(client.app).post(API + f"/entitlements/{ent['id']}/grants",
                                                               headers=c.headers()))
    assert sum(r.status_code == 201 for r in results) == 3
    with SessionLocal() as db:
        assert db.scalar(select(Entitlement.used_count)) == 3


def test_revoked_entitlement_blocks_download(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    ent = _entitlement(c)
    token = c.post(f"/entitlements/{ent['id']}/grants").json()["token"]
    admin = make_staff(client, ["administrator"])
    assert admin.post(f"/admin/entitlements/{ent['id']}/status", {"status": "REVOKED", "reason": "chargeback"}).status_code == 200
    assert c.post("/downloads/redeem", {"token": token}).status_code == 403
    r = c.post(f"/entitlements/{ent['id']}/grants")
    assert r.status_code == 403 and r.json()["error"]["code"] == "ENTITLEMENT_REVOKED"


def test_unpaid_users_have_no_entitlements(client):
    (p,) = catalogue(client)
    c = make_customer(client)
    from tests.finance import checkout, start_payment

    order = checkout(c, [p])
    start_payment(c, order["id"])
    assert c.get("/me/entitlements").json()["total"] == 0


# ------------------------------------------------------------------ receipts
def test_receipt_pdf_generated_and_downloadable(client, mail):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    rec = c.get("/me/receipts").json()["items"][0]
    assert rec["generation_status"] == "GENERATED" and rec["download_available"]
    r = c.get(f"/receipts/{rec['id']}/download")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    txt = "".join(pg.extract_text() for pg in PdfReader(io.BytesIO(r.content)).pages)
    assert rec["receipt_number"] in txt and "₦2,500.00" in txt and "WAT" in txt and "not a tax invoice" in txt
    import hashlib

    assert hashlib.sha256(r.content).hexdigest() == r.headers["x-content-checksum-sha256"]
    assert any(rec["receipt_number"] in m.subject for m in mail.outbox)


def test_receipt_pdf_retry_reuses_identity(client):
    from app.integrations.storage.provider import get_storage

    (p,) = catalogue(client)
    c = make_customer(client)
    storage = get_storage()
    storage.fail_writes = True
    try:
        pay(client, c, [p])
    finally:
        storage.fail_writes = False
    rec = c.get("/me/receipts").json()["items"][0]
    assert rec["generation_status"] == "PENDING"
    assert c.get(f"/receipts/{rec['id']}/download").json()["error"]["code"] == "RECEIPT_NOT_READY"
    # payment remains successful despite the receipt/storage failure (plan §13.4)
    assert c.get("/me/orders").json()["items"][0]["status"] == "PAID"
    with SessionLocal() as db:
        db.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE status = 'PENDING'"))
        db.commit()
    drain()
    rec2 = c.get("/me/receipts").json()["items"][0]
    assert rec2["generation_status"] == "GENERATED" and rec2["receipt_number"] == rec["receipt_number"]


def test_render_receipt_unit():
    snap = {"receipt_number": "PZ-RCT-2026-000001", "issued_at": utcnow().isoformat(),
            "seller": {"name": "PrepZendra", "address": "Abuja", "email": "s@x.ng", "tax_id": None},
            "buyer": {"name": "Ada", "email": "ada@example.com"}, "order_reference": "PZ-1", "payment_reference": "PZP-1",
            "payment_date": utcnow().isoformat(), "items": [{"title": "Pack", "unit_price_kobo": 100, "discount_kobo": 0,
                                                             "line_total_kobo": 100}],
            "subtotal_kobo": 100, "discount_kobo": 0, "total_paid_kobo": 100, "currency": "NGN",
            "tax": {"note": "Receipt only."}}
    assert render_receipt(snap).startswith(b"%PDF")


# ------------------------------------------------------------------ notifications & outbox
def test_email_failure_does_not_reverse_payment(client, mail):
    (p,) = catalogue(client)
    c = make_customer(client)
    mail.fail_next = 50
    order, _ = pay(client, c, [p])
    assert c.get(f"/orders/{order['id']}").json()["status"] == "PAID"
    with SessionLocal() as db:
        pending = db.scalar(select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == "PENDING",
                                                                                OutboxEvent.attempts > 0))
    assert pending >= 1  # will be retried with back-off
    mail.fail_next = 0
    with SessionLocal() as db:
        db.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE status = 'PENDING'"))
        db.commit()
    drain()
    assert any("Payment confirmed" in m.subject for m in mail.outbox)


def test_no_duplicate_logical_notifications(client, mail):
    (p,) = catalogue(client)
    c = make_customer(client)
    pay(client, c, [p])
    with SessionLocal() as db:
        ev = db.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "payment.succeeded"))
    emit_event("payment.succeeded", dict(ev.payload))  # duplicate delivery of the same logical event
    before = sum("Payment confirmed" in m.subject for m in mail.outbox)
    drain()
    assert sum("Payment confirmed" in m.subject for m in mail.outbox) == before == 1


def test_outbox_failed_event_management(client):
    admin = make_staff(client, ["administrator"])
    emit_event("receipt.issued", {"receipt_id": str(uuid.uuid4()), "user_id": str(uuid.uuid4())})
    emit_event("user.registered", {"user_id": str(uuid.uuid4()), "token_enc": "corrupt"})
    # user.registered for unknown user returns early; force a failure on a malformed payload
    emit_event("entitlement.created", {"entitlement_id": "not-a-uuid"})
    for _ in range(settings.OUTBOX_MAX_ATTEMPTS):
        with SessionLocal() as db:
            db.execute(text("UPDATE outbox_events SET next_attempt_at = now() WHERE status = 'PENDING'"))
            db.commit()
        drain()
    failed = admin.get("/admin/operations/events", params={"status": "FAILED"}).json()
    assert failed["total"] == 1 and "ValueError" in failed["items"][0]["last_error"]
    assert admin.post(f"/admin/operations/events/{failed['items'][0]['id']}/retry").status_code == 200
    assert admin.get("/admin/operations/summary").json()["outbox"]["FAILED"] == 0


def test_email_delivery_webhook(client, mail):
    c = make_customer(client)
    client.post(API + "/auth/password/reset-request", json={"email": c.email})
    drain()
    with SessionLocal() as db:
        n = db.scalar(select(Notification).where(Notification.template == "password_reset"))
    body = json.dumps({"type": "email.bounced", "data": {"email_id": n.provider_message_id}}).encode()
    assert client.post(API + "/webhooks/email", content=body, headers={"x-email-signature": "bad"}).status_code == 403
    r = client.post(API + "/webhooks/email", content=body, headers={"x-email-signature": sign_email_webhook(body)})
    assert r.json()["status"] == "applied"
    with SessionLocal() as db:
        assert db.get(Notification, n.id).status == "BOUNCED"


def test_outbox_transactional_atomicity(client):
    """An event emitted in a rolled-back transaction must never be delivered."""
    emit_event("user.security_alert", {"user_id": str(uuid.uuid4()), "reason": "x"}, commit=False)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(OutboxEvent)) == 0


@pytest.mark.performance
def test_isolated_process_execution():
    from app.workers.isolation import IsolationError, run_isolated

    old = settings.PDF_ISOLATION
    settings.PDF_ISOLATION = "process"
    try:
        clean, pages, _ = run(run_isolated(sanitise, make_pdf(2), timeout=60))
        assert pages == 2
        with pytest.raises(IsolationError):
            run(run_isolated(sanitise, b"%PDF-1.4 junk %%EOF", timeout=60))
    finally:
        settings.PDF_ISOLATION = old


def test_scheduled_jobs_entrypoints(client):
    from app.workers import tasks

    # run_job is the synchronous bridge Celery and the CLI use: each job runs on its own event loop.
    assert tasks.run_job(tasks.dispatch_outbox) == 0
    assert isinstance(tasks.run_job(tasks.reconcile_payments), dict)
    assert tasks.run_job(tasks.publish_scheduled_content) == 0
    assert tasks.run_job(tasks.expire_jobs) == 0
    assert tasks.run_job(tasks.expire_orders) == 0
    assert tasks.run_job(tasks.release_expired_grants) == 0
    assert tasks.run_job(tasks.purge_idempotency) == 0
    assert tasks.run_job(tasks.purge_expired_tokens) >= 0
    _ = timedelta(seconds=1)
