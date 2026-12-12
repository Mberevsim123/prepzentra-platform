"""PDF processing: sanitisation, personalised watermarking and receipt rendering.

Deliberately free of application imports so it can run inside an isolated, resource-limited child process
(see `app.workers.isolation`).
"""

from __future__ import annotations

import html
import io
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, NameObject

MAX_PAGES = 3000
_DANGEROUS_ACTIONS = {"/JavaScript", "/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE", "/RichMediaExecute",
                      "/Rendition", "/Sound", "/Movie"}
_DANGEROUS_ANNOTS = {"/FileAttachment", "/RichMedia", "/Movie", "/Sound", "/Screen", "/3D", "/Widget"}


class PdfRejected(Exception):
    pass


def _resolve(obj: Any) -> Any:
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _annotation_is_dangerous(annot: Any) -> bool:
    a = _resolve(annot)
    if a.get("/Subtype") in _DANGEROUS_ANNOTS:
        return True
    action = _resolve(a.get("/A")) if a.get("/A") is not None else None
    if action is not None and action.get("/S") in _DANGEROUS_ACTIONS:
        return True
    return a.get("/AA") is not None


def sanitise(data: bytes) -> tuple[bytes, int, list[str]]:
    """Rebuild the document page-by-page, dropping active content.

    Removes: document-level OpenAction/AA/JavaScript/EmbeddedFiles/AcroForm/XFA (by not copying the catalog),
    page-level /AA, and annotations carrying scripts, launch/submit actions, attachments or rich media.
    Returns (clean_bytes, page_count, removed_items).
    """
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfRejected("encrypted PDFs are not accepted")
        n = len(reader.pages)
    except PdfRejected:
        raise
    except Exception as exc:  # malformed structure
        raise PdfRejected(f"unparseable PDF: {type(exc).__name__}") from exc
    if n == 0:
        raise PdfRejected("PDF has no pages")
    if n > MAX_PAGES:
        raise PdfRejected("PDF has too many pages")
    removed: list[str] = []
    root = reader.trailer["/Root"]
    for key in ("/OpenAction", "/AA", "/AcroForm"):
        if key in root:
            removed.append(key)
    names = _resolve(root.get("/Names")) if root.get("/Names") is not None else None
    if names is not None:
        for key in ("/JavaScript", "/EmbeddedFiles"):
            if key in names:
                removed.append(f"/Names{key}")
    writer = PdfWriter()
    for page in reader.pages:
        if "/AA" in page:
            del page[NameObject("/AA")]
            removed.append("/Page/AA")
        annots = page.get("/Annots")
        if annots is not None:
            kept = ArrayObject()
            for annot in _resolve(annots):
                if _annotation_is_dangerous(annot):
                    removed.append(f"/Annot{_resolve(annot).get('/Subtype')}")
                else:
                    kept.append(annot)
            if kept:
                page[NameObject("/Annots")] = kept
            else:
                del page[NameObject("/Annots")]
        writer.add_page(page)
    writer.add_metadata({"/Producer": "PrepZendra sanitiser", "/Creator": "PrepZendra"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(), n, removed


def _overlay(width: float, height: float, lines: list[str]) -> Any:
    from reportlab.lib.colors import Color
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setFillColor(Color(0.55, 0.55, 0.55, alpha=0.18))
    c.setFont("Helvetica-Bold", max(14, min(width, height) / 22))
    c.saveState()
    c.translate(width / 2, height / 2)
    c.rotate(35)
    c.drawCentredString(0, 0, lines[0])
    c.restoreState()
    c.setFillColor(Color(0.35, 0.35, 0.35, alpha=0.75))
    c.setFont("Helvetica", 7)
    c.drawString(24, 14, " · ".join(lines))
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def watermark(data: bytes, lines: list[str], metadata: dict[str, str] | None = None) -> bytes:
    """Stamp every page with a personalised watermark (deterrent; cannot prevent copying — plan §14.5)."""
    writer = PdfWriter(clone_from=io.BytesIO(data))  # input is the already-sanitised clean file
    cache: dict[tuple[int, int], Any] = {}
    for page in writer.pages:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        key = (round(w), round(h))
        if key not in cache:
            cache[key] = _overlay(w, h, lines)
        page.merge_page(cache[key])
    writer.add_metadata({"/Producer": "PrepZendra", **(metadata or {})})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


FONT_DIR = Path(__file__).with_name("fonts")
BODY_FONT, BOLD_FONT = "DejaVuSans", "DejaVuSans-Bold"  # bundled: the built-in PDF fonts have no ₦ sign


def document_styles() -> Any:
    """reportlab's sample styles, switched to the bundled DejaVu Sans so ₦ (and other non-Latin-1 text) renders."""
    from reportlab.lib.fonts import addMapping
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if BODY_FONT not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(BODY_FONT, str(FONT_DIR / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont(BOLD_FONT, str(FONT_DIR / "DejaVuSans-Bold.ttf")))
        for bold, italic, face in ((0, 0, BODY_FONT), (1, 0, BOLD_FONT), (0, 1, BODY_FONT), (1, 1, BOLD_FONT)):
            addMapping(BODY_FONT, bold, italic, face)
    styles = getSampleStyleSheet()
    for style in styles.byName.values():
        if hasattr(style, "fontName"):
            style.fontName = BOLD_FONT if "Bold" in style.fontName or style.name.startswith(("Title", "Heading")) else BODY_FONT
    return styles


def render_receipt(snapshot: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.core.formatting import naira, wat_datetime

    def markup(value: Any) -> str:
        # Paragraph parses XML-like markup: every interpolated value is escaped. unescape() first keeps receipts
        # whose immutable snapshots were stored HTML-escaped by earlier releases rendering correctly.
        return html.escape(html.unescape(str(value or "")), quote=False)

    styles = document_styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=f"Receipt {snapshot['receipt_number']}",
                            author=snapshot["seller"]["name"])
    seller, buyer = snapshot["seller"], snapshot["buyer"]
    story: list[Any] = [
        Paragraph(f"<b>{markup(seller['name'])}</b> — Payment Receipt", styles["Title"]),
        Paragraph(f"Receipt No: <b>{markup(snapshot['receipt_number'])}</b>", styles["Normal"]),
        Paragraph(f"Issued: {wat_datetime(snapshot['issued_at'])}", styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    meta = [["Seller", f"{seller['name']}, {seller['address']} ({seller['email']})"
                       + (f" · Tax ID {seller['tax_id']}" if seller.get("tax_id") else "")],
            ["Buyer", f"{buyer.get('name') or ''} <{buyer['email']}>"],
            ["Order reference", snapshot["order_reference"]],
            ["Payment reference", snapshot["payment_reference"]],
            ["Payment date", wat_datetime(snapshot["payment_date"])]]
    t = Table(meta, colWidths=[40 * mm, 130 * mm])
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), BODY_FONT), ("FONT", (0, 0), (0, -1), BOLD_FONT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [t, Spacer(1, 6 * mm)]
    rows = [["Item", "Price (₦)", "Discount (₦)", "Amount (₦)"]]
    for item in snapshot["items"]:
        rows.append([Paragraph(markup(item["title"]), styles["Normal"]), naira(item["unit_price_kobo"]),
                     naira(item["discount_kobo"]), naira(item["line_total_kobo"])])
    rows += [["", "", "Subtotal", naira(snapshot["subtotal_kobo"])],
             ["", "", "Discount", naira(snapshot["discount_kobo"])],
             ["", "", "Total paid", naira(snapshot["total_paid_kobo"])]]
    items = Table(rows, colWidths=[85 * mm, 28 * mm, 28 * mm, 30 * mm])
    items.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d4ed8")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONT", (0, 0), (-1, -1), BODY_FONT), ("FONT", (0, 0), (-1, 0), BOLD_FONT), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -4), 0.25, colors.grey), ("FONT", (2, -1), (-1, -1), BOLD_FONT),
    ]))
    story += [items, Spacer(1, 8 * mm),
              Paragraph(f"All amounts in Nigerian naira (₦, {markup(snapshot['currency'])}). Times are Nigeria time (WAT). "
                        f"{markup(snapshot['tax']['note'])}", styles["Italic"]),
              Paragraph("Card details are never stored or shown on this receipt.", styles["Italic"])]
    doc.build(story)
    return buf.getvalue()


def page_count(data: bytes) -> int:
    return len(PdfReader(io.BytesIO(data), strict=False).pages)


_FONT_BOLD = Path(__file__).parent / "fonts" / "DejaVuSans-Bold.ttf"


def render_preview_page(data: bytes, index: int, width: int = 1000) -> bytes:
    """One page of a preview PDF as a WebP image marked "PREVIEW", for viewing on the site without a download.

    `index` is 0-based. Runs in the isolated child process (pdfium parses the document).
    """
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw, ImageFont

    doc = pdfium.PdfDocument(data)
    try:
        if not 0 <= index < len(doc):
            raise PdfRejected("page out of range")
        page = doc[index]
        scale = max(0.5, min(3.0, width / max(page.get_width(), 1)))
        image = page.render(scale=scale).to_pil().convert("RGB")
        page.close()
    finally:
        doc.close()

    # A light diagonal watermark: clearly a sample, still readable.
    w, h = image.size
    mark = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    font = ImageFont.truetype(str(_FONT_BOLD), max(24, w // 14))
    text = "PREVIEW · PrepZentra"
    draw = ImageDraw.Draw(mark)
    tw = draw.textlength(text, font=font)
    band = Image.new("RGBA", (int(tw) + 40, font.size + 30), (0, 0, 0, 0))
    ImageDraw.Draw(band).text((20, 10), text, font=font, fill=(15, 23, 42, 30))
    band = band.rotate(32, expand=True)
    if band.width > w:  # keep the whole mark on the page
        band = band.resize((w, round(band.height * w / band.width)))
    mark.alpha_composite(band, ((w - band.width) // 2, (h - band.height) // 2))
    image = Image.alpha_composite(image.convert("RGBA"), mark).convert("RGB")
    out = io.BytesIO()
    image.save(out, "WEBP", quality=80, method=4)
    return out.getvalue()
