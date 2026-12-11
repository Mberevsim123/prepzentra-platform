"""Uploads are scanned within seconds and never stay "scanning" for ever."""

from __future__ import annotations

import os
import time

import pytest
from sqlalchemy import text

from app.core.config import settings
from tests.db import SessionLocal
from tests.factories import make_pdf, upload
from tests.helpers import drain, make_staff


def _draft(editor) -> str:
    r = editor.post("/admin/products", {"title": "Nursing entrance practice pack", "summary": "Practice questions",
                                        "price_kobo": 250_000})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_upload_is_scanned_inline_within_five_seconds(client, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_INLINE_SECONDS", 5)
    editor = make_staff(client, ["editor"])
    started = time.monotonic()
    r = upload(editor, _draft(editor), make_pdf(6))
    elapsed = time.monotonic() - started
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "READY" and r.json()["scan_status"] == "CLEAN"
    assert r.json()["page_count"] == 6
    assert elapsed < 5
    drain()  # the queued event finds the file already processed and does nothing
    assert editor.get(f"/admin/files/{r.json()['id']}").json()["status"] == "READY"


def test_inline_failure_falls_back_to_worker(client, monkeypatch):
    monkeypatch.setattr(settings, "FILE_SCAN_INLINE_SECONDS", 5)
    from app.integrations.scanning import scanner as scanner_mod

    class Down:
        async def scan(self, data):
            raise RuntimeError("scanner unreachable")

    editor = make_staff(client, ["editor"])
    scanner_mod.set_scanner(Down())
    try:
        r = upload(editor, _draft(editor), make_pdf(2))
    finally:
        scanner_mod.set_scanner(None)
    assert r.status_code == 202 and r.json()["status"] == "QUARANTINED"
    drain()
    assert editor.get(f"/admin/files/{r.json()['id']}").json()["status"] == "READY"


def test_missing_object_is_marked_failed_not_left_scanning(client):
    editor = make_staff(client, ["editor"])
    f = upload(editor, _draft(editor), make_pdf(2)).json()
    os.remove(os.path.join(settings.STORAGE_LOCAL_PATH, f["object_key"]) if "object_key" in f else _object_path(f["id"]))
    drain()
    got = editor.get(f"/admin/files/{f['id']}").json()
    assert got["status"] == "REJECTED" and got["scan_status"] == "ERROR"
    assert "Upload it again" in (got.get("scan_detail") or "")


def test_last_attempt_settles_the_file(client):
    editor = make_staff(client, ["editor"])
    from app.integrations.scanning import scanner as scanner_mod

    class Down:
        async def scan(self, data):
            raise RuntimeError("scanner unreachable")

    f = upload(editor, _draft(editor), make_pdf(2)).json()
    with SessionLocal() as db:  # pretend every earlier retry has already failed
        db.execute(text("UPDATE outbox_events SET attempts = :n WHERE event_type = 'file.uploaded' "
                        "AND payload->>'file_id' = :id"), {"n": settings.OUTBOX_MAX_ATTEMPTS - 1, "id": f["id"]})
        db.commit()
    scanner_mod.set_scanner(Down())
    try:
        drain()
    finally:
        scanner_mod.set_scanner(None)
    got = editor.get(f"/admin/files/{f['id']}").json()
    assert got["status"] == "REJECTED" and got["scan_status"] == "ERROR"


def _object_path(file_id: str) -> str:
    with SessionLocal() as db:
        key = db.execute(text("SELECT object_key FROM product_files WHERE id = :id"), {"id": file_id}).scalar_one()
    return os.path.join(settings.STORAGE_LOCAL_PATH, key)


pytestmark = pytest.mark.filterwarnings("ignore")
