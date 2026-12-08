"""Stored text is plain; every HTML/markup output escapes it at render time."""

from __future__ import annotations

from app.core.text import HIGHLIGHT_START, HIGHLIGHT_STOP, plain_text, safe_snippet
from app.integrations.pdf.tools import render_receipt


def test_plain_text_keeps_real_characters_and_strips_markup():
    assert plain_text("Banking & <b>Finance</b>") == "Banking & Finance"
    assert plain_text("  WAEC <script>alert(1)</script> 2025 ") == "WAEC alert(1) 2025"


def test_snippet_escapes_everything_but_its_own_highlight():
    raw = f"a {HIGHLIGHT_START}<img src=x onerror=alert(1)>{HIGHLIGHT_STOP} & b"
    assert safe_snippet(raw) == "a <mark>&lt;img src=x onerror=alert(1)&gt;</mark> &amp; b"
    assert safe_snippet(None) is None


def _snapshot(title: str) -> dict:
    return {"receipt_number": "PZR-2026-000001", "issued_at": "2026-12-08T10:00:00", "order_reference": "PZO-1",
            "payment_reference": "PZP-1", "payment_date": "2026-12-08T10:00:00", "currency": "NGN",
            "seller": {"name": "PrepZendra & Co", "address": "Abuja", "email": "s@example.com", "tax_id": None},
            "buyer": {"name": "Ada", "email": "ada@example.com", "user_id": "x"},
            "items": [{"title": title, "unit_price_kobo": 100, "discount_kobo": 0, "line_total_kobo": 100}],
            "subtotal_kobo": 100, "discount_kobo": 0, "total_paid_kobo": 100, "tax": {"note": "VAT exempt", "vat_kobo": 0}}


def test_receipt_renders_titles_with_markup_characters():
    for title in ("Maths & English <Past> Questions", "Legacy &amp; escaped title", "<b>unclosed"):
        assert render_receipt(_snapshot(title)).startswith(b"%PDF")
