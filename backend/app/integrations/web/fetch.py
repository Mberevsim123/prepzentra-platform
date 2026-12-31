"""SSRF-safe web fetching for research agents (docs/agents.md §3, §9).

Controls, all enforced in code:
- http/https only; no credentials in URLs; default ports only (unless the host is explicitly allowed as internal).
- Every hostname is resolved and EVERY address must be public (no private, loopback, link-local, multicast,
  reserved or unspecified ranges), checked again on each redirect hop (max `WEB_FETCH_MAX_REDIRECTS`).
- robots.txt is honoured for our user agent; per-domain politeness delay; blocked-domain list.
- Size cap (streamed), time cap, text content types only. Pages are returned as plain text: scripts, styles and
  markup are dropped, and the result is untrusted data for the caller to wrap.

Residual risk (documented): DNS can change between our check and the connection (rebinding). The window is small,
redirects are re-checked, and responses are size/time bounded; production should additionally route agent egress
through a proxy that enforces the same public-address rule.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import settings

Resolver = Callable[[str], Awaitable[list[str]]]
TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml")


class WebFetchError(Exception):
    """A refusal or failure whose message is safe to show to staff and to the model."""


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    content_type: str
    title: str
    text: str
    description: str | None = None
    published_at: datetime | None = None
    links: list[str] = field(default_factory=list)


def _origin(url: str) -> str:
    p = urlsplit(url)
    port = p.port or (443 if p.scheme == "https" else 80)
    return f"{p.scheme}://{(p.hostname or '').lower()}:{port}"


async def system_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({i[4][0] for i in infos})


def _is_public(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local
                                 or ip.is_private or ip.is_unspecified)


class Fetcher:
    def __init__(self, *, client: httpx.AsyncClient | None = None, resolver: Resolver = system_resolver,
                 internal_origins: frozenset[str] = frozenset()) -> None:
        self.client = client or httpx.AsyncClient(timeout=settings.WEB_FETCH_TIMEOUT_SECONDS, follow_redirects=False)
        self.resolver = resolver
        # Exact origins (scheme://host:port) of our OWN site that the Quality agent may audit even on a private
        # address. Nothing else on that host (API, Redis, PostgreSQL ports) is reachable, and only calls that pass
        # allow_internal=True (own-site audit tools) may use it at all.
        self.internal_origins = frozenset(_origin(o) for o in internal_origins)
        self._robots: dict[str, tuple[float, RobotFileParser | None]] = {}
        self._last_hit: dict[str, float] = {}

    # ------------------------------------------------------------------ checks
    async def check_url(self, url: str, *, allow_internal: bool = False) -> str:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise WebFetchError("Only http and https URLs can be fetched.")
        if parts.username or parts.password:
            raise WebFetchError("URLs with embedded credentials are not allowed.")
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            raise WebFetchError("The URL has no host.")
        if any(host == d or host.endswith("." + d) for d in settings.WEB_BLOCKED_DOMAINS):
            raise WebFetchError(f"The domain {host} is blocked.")
        internal = allow_internal and _origin(url) in self.internal_origins
        if parts.port not in (None, 80, 443) and not internal:
            raise WebFetchError("Only default web ports are allowed.")
        if not internal:
            try:
                ipaddress.ip_address(host)
                literal = True
            except ValueError:
                literal = False
            addrs = [host] if literal else await self._resolve(host)
            if not addrs or not all(_is_public(a) for a in addrs):
                raise WebFetchError(f"{host} does not resolve to a public internet address.")
        return host

    async def _resolve(self, host: str) -> list[str]:
        try:
            return await self.resolver(host)
        except OSError as exc:
            raise WebFetchError(f"Could not resolve {host}.") from exc

    async def _polite(self, host: str) -> None:
        gap = settings.WEB_DOMAIN_MIN_INTERVAL_SECONDS
        last = self._last_hit.get(host)
        if last is not None and gap > 0:
            wait = gap - (time.monotonic() - last)
            if wait > 0:
                await asyncio.sleep(min(wait, gap))
        self._last_hit[host] = time.monotonic()

    async def allowed_by_robots(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        cached = self._robots.get(origin)
        if cached is None or time.monotonic() - cached[0] > 3600:
            parser: RobotFileParser | None = RobotFileParser()
            try:
                resp = await self._get(origin + "/robots.txt", max_bytes=200_000, robots=False)
                if resp[0] >= 400:
                    parser = None  # no robots.txt (or error) → allowed
                else:
                    parser.parse(resp[2].splitlines())
            except WebFetchError:
                parser = None
            self._robots[origin] = (time.monotonic(), parser)
            cached = self._robots[origin]
        parser = cached[1]
        return True if parser is None else parser.can_fetch(settings.WEB_USER_AGENT, url)

    # ------------------------------------------------------------------ fetch
    async def _get(self, url: str, *, max_bytes: int, robots: bool = True, method: str = "GET",
                   allow_internal: bool = False) -> tuple[int, str, str, str]:
        status, final_url, body, ctype, encoding = await self._get_bytes(
            url, max_bytes=max_bytes, robots=robots, method=method, allow_internal=allow_internal)
        return status, final_url, body.decode(encoding or "utf-8", errors="replace"), ctype

    async def _get_bytes(self, url: str, *, max_bytes: int, robots: bool = True, method: str = "GET",
                         allow_internal: bool = False,
                         accept: str = "text/html,text/plain;q=0.9") -> tuple[int, str, bytes, str, str | None]:
        current = url
        for _ in range(settings.WEB_FETCH_MAX_REDIRECTS + 1):
            host = await self.check_url(current, allow_internal=allow_internal)  # every hop re-checked
            if robots and not await self.allowed_by_robots(current):
                raise WebFetchError("The site's robots.txt does not allow automated access to this page.")
            await self._polite(host)
            try:
                async with self.client.stream(method, current, headers={"User-Agent": settings.WEB_USER_AGENT,
                                                                       "Accept": accept}) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                        current = urljoin(current, resp.headers["location"])
                        continue
                    ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    chunks, size = [], 0
                    if method == "GET":
                        async for chunk in resp.aiter_bytes():
                            size += len(chunk)
                            if size > max_bytes:
                                raise WebFetchError("The page is too large to fetch.")
                            chunks.append(chunk)
                    return resp.status_code, current, b"".join(chunks), ctype, resp.encoding
            except httpx.TimeoutException as exc:
                raise WebFetchError("The site took too long to respond.") from exc
            except httpx.TransportError as exc:
                raise WebFetchError("The site could not be reached.") from exc
        raise WebFetchError("Too many redirects.")

    async def status(self, url: str) -> int:
        """Reachability check (link checking): status code after safe redirects, no body read. Public URLs only."""
        return (await self._get(url, max_bytes=0, method="HEAD"))[0]

    async def get_html(self, url: str, *, allow_internal: bool = False) -> tuple[int, str, str]:
        """Raw HTML (structural audits of our own pages); same safety rules as `fetch`."""
        status, final_url, body, ctype = await self._get(url, max_bytes=settings.WEB_FETCH_MAX_BYTES,
                                                         allow_internal=allow_internal)
        if ctype and ctype not in TEXT_TYPES:
            raise WebFetchError(f"Unsupported content type: {ctype}.")
        return status, final_url, body

    async def fetch_pdf(self, url: str) -> bytes:
        """A public PDF (official syllabuses); same safety rules as `fetch`."""
        status, _, body, _, _ = await self._get_bytes(url, max_bytes=settings.WEB_FETCH_MAX_PDF_BYTES,
                                                      accept="application/pdf")
        if status >= 400:
            raise WebFetchError(f"The page returned HTTP {status}.")
        if not body.startswith(b"%PDF-"):
            raise WebFetchError("The address did not return a PDF.")
        return body

    async def fetch(self, url: str) -> FetchResult:
        status, final_url, body, ctype = await self._get(url, max_bytes=settings.WEB_FETCH_MAX_BYTES)
        if status >= 400:
            raise WebFetchError(f"The page returned HTTP {status}.")
        if ctype and ctype not in TEXT_TYPES:
            raise WebFetchError(f"Unsupported content type: {ctype}.")
        if ctype == "text/plain":
            return FetchResult(url=url, final_url=final_url, status=status, content_type=ctype, title="",
                               text=_squash(body)[:200_000])
        page = _Extractor(final_url)
        page.feed(body)
        return FetchResult(url=url, final_url=final_url, status=status, content_type=ctype or "text/html",
                           title=_squash(page.title)[:300], text=_squash(" ".join(page.text))[:200_000],
                           description=page.description, published_at=page.published_at(), links=page.links[:200])


def _squash(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


class _Extractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
    DATE_META = {"article:published_time", "og:published_time", "datepublished", "date", "dc.date", "pubdate"}

    def __init__(self, base: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.text, self.links = base, "", [], []
        self.description: str | None = None
        self._dates: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag in self.SKIP:
            self._skip += 1
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key == "description" and not self.description:
                self.description = a.get("content", "")[:500]
            if key in self.DATE_META and a.get("content"):
                self._dates.append(a["content"])
        elif tag == "time" and a.get("datetime"):
            self._dates.append(a["datetime"])
        elif tag == "a" and a.get("href") and len(self.links) < 500:
            href = urljoin(self.base, a["href"])
            if href.startswith(("http://", "https://")):
                self.links.append(href.split("#")[0])

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.text.append(data)

    def published_at(self) -> datetime | None:
        for raw in self._dates:
            try:
                return datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            except ValueError:
                continue
        return None


_fetcher: Fetcher | None = None


def get_fetcher() -> Fetcher:
    global _fetcher
    if _fetcher is None:
        _fetcher = Fetcher(internal_origins=frozenset({settings.FRONTEND_BASE_URL}))  # our own site, exact origin only
    return _fetcher


def set_fetcher(fetcher: Fetcher | None) -> None:
    global _fetcher
    _fetcher = fetcher
