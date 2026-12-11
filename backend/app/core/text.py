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


# ------------------------------------------------------------------------------------------ professional plain text
_HTML_BLOCK = re.compile(r"</?(p|ul|ol|li|br|strong|b|em|i|h[1-6]|div|a|span|table|tr|td|th)\b[^>]*>", re.I)
_BULLET = re.compile(r"^\s*(?:[-*+•▪●]|\d+[.)])\s+")


def _html_to_text(value: str) -> str:
    import html as _h

    s = re.sub(r"(?i)<br\s*/?>", "\n", value)
    s = re.sub(r"(?i)<li\b[^>]*>", "\n• ", s)
    s = re.sub(r"(?i)</(p|div|h[1-6]|ul|ol|table|tr)>", "\n\n", s)
    s = re.sub(r"(?i)</t[dh]>", " ", s)
    s = re.sub(r"<[^>]+>", "", s)
    return "\n".join(line.strip() for line in _h.unescape(s).split("\n"))


def _table_to_lines(lines: list[str]) -> list[str]:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines
            if not re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", ln)]
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    if not body:
        return ["• " + ", ".join(c for c in header if c)]
    out = []
    for row in body:
        parts = [f"{h}: {v}" if h else v for h, v in zip(header, row, strict=False) if v]
        out.append("• " + "; ".join(parts))
    return out


def professional_text(value: str | None) -> str:
    """Clean, readable plain text from model output: Markdown and HTML markup removed, lists as "•" bullets, tables
    as "Label: value" lines, links as "text (url)", spacing normalised. Wording is unchanged."""
    if not value:
        return ""
    s = value.replace("\r\n", "\n")
    s = re.sub(r"(?is)<(script|style|iframe|object|template)\b.*?</\1\s*>", "", s)  # dangerous blocks vanish entirely
    s = re.sub(r"(?is)<(script|style|iframe|object|template)\b[^>]*/?>", "", s)
    # Inline code is literal text (e.g. "exactly one `<h1>`"): protect it so mentioned tags are not treated as markup.
    spans: list[str] = []

    def _keep(m: re.Match[str]) -> str:
        spans.append(m.group(1))
        return f"\x00{len(spans) - 1}\x00"

    s = re.sub(r"`([^`\n]+)`", _keep, s)
    if _HTML_BLOCK.search(s):
        s = _html_to_text(s)
    s = re.sub(r"```[a-zA-Z0-9_-]*\n?(.*?)```", r"\1", s, flags=re.S)  # code fences → their content
    out: list[str] = []
    table: list[str] = []
    for line in s.split("\n"):
        if line.strip().startswith("|") and line.count("|") >= 2:
            table.append(line)
            continue
        if table:
            out += _table_to_lines(table)
            table = []
        stripped = line.strip()
        if re.fullmatch(r"[-*_=]{3,}", stripped):  # horizontal rules
            out.append("")
            continue
        heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if heading:
            out += ["", heading.group(1).strip().rstrip(":") + ":" if not heading.group(1).strip().endswith((".", "?", "!")) else heading.group(1).strip()]
            continue
        if _BULLET.match(line) and not re.match(r"^\s*\d+[.)]\s", line):
            line = "• " + _BULLET.sub("", line, count=1)
        elif re.match(r"^\s*>\s?", line):
            line = re.sub(r"^\s*>\s?", "", line)
        out.append(line.rstrip())
    if table:
        out += _table_to_lines(table)
    s = "\n".join(out)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", s)  # [text](url)
    s = re.sub(r"(\*\*|__)(.+?)\1", r"\2", s)                       # bold
    s = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"\1", s)  # italic *x*
    s = re.sub(r"(?<![\w_])_(?!\s)([^_\n]+?)(?<!\s)_(?![\w_])", r"\1", s)    # italic _x_
    s = re.sub(r"`([^`\n]+)`", r"\1", s)                              # inline code (unprotected leftovers)
    s = re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], s)  # restore protected code spans verbatim
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def text_to_html(value: str | None) -> str | None:
    """Plain text (paragraphs separated by blank lines, "•" bullet lines) → simple HTML for display. Text that
    already contains HTML is returned unchanged (it is sanitised separately)."""
    import html as _h

    if value is None or _HTML_BLOCK.search(value):
        return value
    blocks = [b.strip() for b in re.split(r"\n\s*\n", value.replace("\r\n", "\n")) if b.strip()]
    out = []
    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if all(_BULLET.match(ln) for ln in lines):
            items = "".join(f"<li>{_h.escape(_BULLET.sub('', ln, count=1))}</li>" for ln in lines)
            out.append(f"<ul>{items}</ul>")
        else:
            out.append("<p>" + "<br>".join(_h.escape(ln) for ln in lines) + "</p>")
    return "".join(out)
