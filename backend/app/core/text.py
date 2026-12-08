"""Text utilities: slugs and HTML sanitisation (XSS defence for stored rich text, plan §15.9)."""

from __future__ import annotations

import re
import secrets
import unicodedata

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
    if value is None:
        return None
    return bleach.clean(value, tags=[], strip=True).strip()


def contains_pattern(term: str) -> str:
    """ILIKE pattern for a literal substring: user-supplied % and _ are escaped (use with escape='\\\\')."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def slugify(value: str, max_length: int = 120) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return (value or "item")[:max_length].strip("-")


def unique_slug(base: str, exists) -> str:  # type: ignore[no-untyped-def]
    slug = slugify(base)
    candidate = slug
    for _ in range(20):
        if not exists(candidate):
            return candidate
        candidate = f"{slug[:110]}-{secrets.token_hex(3)}"
    raise RuntimeError("could not allocate unique slug")
