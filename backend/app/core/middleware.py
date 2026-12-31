"""ASGI middleware: correlation ids, security headers, request size limits, access logging."""

from __future__ import annotations

import asyncio
import json
import re
import time

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings
from app.core.exceptions import error_body
from app.core.logging import get_logger
from app.core.rate_limit import LocalWindow, client_ip, seconds_left
from app.core.request_context import reset_correlation_id, set_correlation_id

log = get_logger("app.access")
_SAFE_ID = re.compile(r"^[A-Za-z0-9\-_.]{8,64}$")

SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
]
_DOCS_CSP = b"default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; frame-ancestors 'none'"


# Anonymous catalogue reads: identical for every visitor (no session-dependent fields), so browsers and a CDN may
# reuse them briefly. Everything else under the API (accounts, cart, admin, errors) stays `no-store`.
_PUBLIC_CACHEABLE = re.compile(
    r"^/(products(/[a-z0-9-]+)?|categories|institutions|employers|jobs(/[a-z0-9-]+)?|job-categories|pages/[a-z0-9-]+|search|exam-subscription-plans|practice/catalogue)$")
_PUBLIC_CACHE = b"public, max-age=60, stale-while-revalidate=300"


class RequestContextMiddleware:
    """Correlation id + security headers + structured access log, implemented as pure ASGI."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        supplied = headers.get(b"x-request-id", b"").decode("latin-1")
        cid = supplied if _SAFE_ID.match(supplied or "") else None
        token = set_correlation_id(cid)
        from app.core.request_context import get_correlation_id

        cid = get_correlation_id()
        started = time.perf_counter()
        status_holder = {"status": 500}
        path = scope.get("path", "")

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                hdrs = list(message.get("headers", []))
                hdrs.append((b"x-request-id", cid.encode()))
                existing = {k.lower() for k, _ in hdrs}
                for k, v in SECURITY_HEADERS:
                    if k == b"content-security-policy" and (path.startswith("/docs") or path.startswith("/redoc")):
                        v = _DOCS_CSP
                    if k not in existing:
                        hdrs.append((k, v))
                if settings.COOKIE_SECURE:
                    hdrs.append((b"strict-transport-security", b"max-age=63072000; includeSubDomains"))
                if path.startswith(settings.API_PREFIX) and b"cache-control" not in existing:
                    public = (scope.get("method") in ("GET", "HEAD") and message["status"] == 200
                              and _PUBLIC_CACHEABLE.match(path[len(settings.API_PREFIX):]))
                    hdrs.append((b"cache-control", _PUBLIC_CACHE if public else b"no-store"))
                message["headers"] = hdrs
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            if not path.startswith("/health"):
                log.info("http_request", method=scope.get("method"), path=path,
                         status=status_holder["status"], duration_ms=duration_ms)
            reset_correlation_id(token)


class FloodGuardMiddleware:
    """Refuses an address that sends far more than a person could, before routing, sessions or the database.

    A last line behind the edge network, which must absorb large attacks. Health checks are never limited.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.window = LocalWindow()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (scope["type"] == "http" and settings.RATE_LIMIT_ENABLED and not scope.get("path", "").startswith("/health")
                and self.window.add(client_ip(Request(scope)), 60) > settings.ADDRESS_REQUESTS_PER_MINUTE):
            await _refuse(send, 429, "RATE_LIMITED", "Too many requests. Please try again shortly.",
                          [(b"retry-after", str(seconds_left(60)).encode())])
            return
        await self.app(scope, receive, send)


class BodySizeLimitMiddleware:
    """Rejects bodies that are too large or arrive too slowly (uploads and webhooks have their own limits)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _limit_for(self, path: str) -> int:
        if path.endswith("/admin/files/uploads"):
            return settings.MAX_UPLOAD_BYTES
        if "/admin/products/" in path and path.endswith("/image"):
            return settings.MAX_IMAGE_BYTES + 65_536  # multipart framing overhead
        if "/webhooks/" in path:
            return settings.MAX_WEBHOOK_BYTES
        return settings.MAX_REQUEST_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = self._limit_for(scope.get("path", ""))
        headers = dict(scope.get("headers") or [])
        declared = headers.get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    await self._reject(send)
                    return
            except ValueError:
                await self._reject(send, 400)
                return
        received = 0

        upload = limit > settings.MAX_REQUEST_BYTES
        deadline = time.monotonic() + (settings.UPLOAD_BODY_SECONDS if upload else settings.REQUEST_BODY_SECONDS)
        complete = False

        async def limited_receive() -> Message:
            nonlocal received, complete
            if complete:  # the body is in; anything further only waits for the client to disconnect
                return await receive()
            try:
                message = await asyncio.wait_for(receive(), max(deadline - time.monotonic(), 0.001))
            except TimeoutError:
                raise _BodyTooSlow() from None
            complete = message["type"] != "http.request" or not message.get("more_body", False)
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise _BodyTooLarge()
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await self._reject(send)
        except _BodyTooSlow:
            await _refuse(send, 408, "REQUEST_TIMEOUT", "The request took too long to arrive.", [(b"connection", b"close")])

    @staticmethod
    async def _reject(send: Send, status: int = 413) -> None:
        await _refuse(send, status, "PAYLOAD_TOO_LARGE" if status == 413 else "BAD_REQUEST",
                      "Request body too large." if status == 413 else "Invalid Content-Length.")


async def _refuse(send: Send, status: int, code: str, message: str, headers: list[tuple[bytes, bytes]] | None = None) -> None:
    body = json.dumps(error_body(code, message)).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), *(headers or [])]})
    await send({"type": "http.response.body", "body": body})


# BaseException: FastAPI turns any ordinary error while reading a body into a generic 400, hiding the real reason.
class _BodyTooLarge(BaseException):
    pass


class _BodyTooSlow(BaseException):
    pass
