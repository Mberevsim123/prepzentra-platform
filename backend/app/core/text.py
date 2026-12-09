"""Text utilities: slugs and HTML sanitisation (XSS defence for stored rich text, plan §15.9)."""

from __future__ import annotations

import html
import re
import secrets
import unicodedata
from collections.abc import Awaitable, Callable

import bleach

ALLOWED_TAGS = ["p", "br", "strong", "em", "b", "i", "u", "ul", "ol", "li", "h2", "h3", "h4", "blockquote",
                "a", "table", "thead", "tbody", "tr", "th", "td", "code", "pre", "hr", "span"]
ALLOWED_ATTRS = {"a": ["href", "title", "rel", "target"], "td": ["colspan", "rowspan"], "th": ["colspan", "rowspan"]}
ALLOWED_PROTOCOLS = ["https", "mailto"]


def sanitize_html(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = bleach.clean(value, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, protocols=ALLOWED_PROTOCOLS, strip=True)
    return bleach.linkify(cleaned, callbacks=[_nofollow], skip_tags=["pre", "code"])


def _nofollow(attrs, new=False):  # type: ignore[no-untyped-def]
    attrs[(None, "rel")] = "nofollow noopener noreferrer"
    return attrs


def plain_text(value: str | None) -> str | None:
    """Strip markup and store TRUE plain text ("A & B", not "A &amp; B"). Output encoding is the renderer's job:
    JSON consumers escape on display, e-mail templates and receipt PDFs escape explicitly, and search snippets are
    escaped in the search service (see HIGHLIGHT_START)."""
    if value is None:
        return None
    return html.unescape(bleach.clean(value, tags=[], strip=True)).strip()


# ts_headline highlight markers: neutral tokens that survive HTML-escaping, swapped for <mark> afterwards.
HIGHLIGHT_START, HIGHLIGHT_STOP = "\u27e6", "\u27e7"
HEADLINE_OPTIONS = f"MaxWords=25, MinWords=8, StartSel={HIGHLIGHT_START}, StopSel={HIGHLIGHT_STOP}"


def safe_snippet(raw: str | None) -> str | None:
    """HTML-escape a ts_headline result, then turn the markers into <mark> — the only markup a snippet may carry."""
    if raw is None:
        return None
    escaped = html.escape(raw, quote=True)
    return escaped.replace(HIGHLIGHT_START, "<mark>").replace(HIGHLIGHT_STOP, "</mark>")


def contains_pattern(term: str) -> str:
    """ILIKE pattern for a literal substring: user-supplied % and _ are escaped (use with escape='\\\\')."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def slugify(value: str, max_length: int = 120) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return (value or "item")[:max_length].strip("-")


async def unique_slug(base: str, exists: Callable[[str], Awaitable[bool]]) -> str:
    """First free slug for `base`; `exists` is an async probe (a repository's `slug_taken`)."""
    slug = slugify(base)
    candidate = slug
    for _ in range(20):
        if not await exists(candidate):
            return candidate
        candidate = f"{slug[:110]}-{secrets.token_hex(3)}"
    raise RuntimeError("could not allocate unique slug")
