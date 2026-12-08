"""Domain factories used across sprint test suites."""

from __future__ import annotations

import io
import uuid

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tests.helpers import API, ApiUser, drain


def make_pdf(pages: int = 3, text: str = "PrepZendra sample past questions", extra: bytes = b"") -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(pages):
        c.drawString(72, 760, f"{text} — page {i + 1}")
        c.showPage()
    c.save()
    data = buf.getvalue()
    if extra:
        data = data.replace(b"%%EOF", extra + b"\n%%EOF")
    return data


def upload(staff: ApiUser, product_id: str, data: bytes | None = None, filename: str = "paper.pdf"):
    return staff.client.post(
        API + "/admin/files/uploads",
        data={"product_id": product_id},
        files={"file": (filename, data if data is not None else make_pdf(), "application/pdf")},
        headers=staff.headers(),
    )


def publish_product(editor: ApiUser, publisher: ApiUser, *, title: str | None = None, price_kobo: int = 250_000,
                    category_id: str | None = None, pages: int = 3) -> dict:
    """Full publication workflow: draft → upload → scan/sanitise (worker) → rights → approve → publish."""
    r = editor.post("/admin/products", {"title": title or f"WAEC Mathematics Past Questions {uuid.uuid4().hex[:5]}",
                                        "summary": "Solved past questions", "description": "<p>Full solutions</p>",
                                        "exam_type": "WAEC", "exam_year": 2025, "price_kobo": price_kobo,
                                        "category_id": category_id})
    assert r.status_code == 201, r.text
    product = r.json()
    r = upload(editor, product["id"], make_pdf(pages))
    assert r.status_code == 202, r.text
    file_id = r.json()["id"]
    drain()  # file pipeline worker: scan + sanitise
    r = editor.post(f"/admin/products/{product['id']}/rights", {
        "rights_holder": "PrepZendra Authors Ltd", "licence_type": "OWNED", "evidence_reference": "CONTRACT-2026-001"})
    assert r.status_code == 201, r.text
    r = publisher.post(f"/admin/rights/{r.json()['id']}/review", {"decision": "APPROVED"})
    assert r.status_code == 200, r.text
    r = publisher.post(f"/admin/files/{file_id}/publish")
    assert r.status_code == 200, r.text
    r = publisher.post(f"/admin/products/{product['id']}/publish")
    assert r.status_code == 200, r.text
    return r.json()

