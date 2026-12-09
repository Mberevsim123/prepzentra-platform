"""Transactional email adapters (plan §16.4). Provider details stay out of business services."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Protocol

import httpx

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)


class EmailError(Exception):
    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str
    idempotency_key: str
    tags: dict[str, str] = field(default_factory=dict)


class EmailProvider(Protocol):
    async def send(self, message: EmailMessage) -> str: ...


class MemoryEmailProvider:
    """Deterministic in-memory provider for tests and local development."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []
        self.fail_next: int = 0

    async def send(self, message: EmailMessage) -> str:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise EmailError("simulated provider outage")
        self.outbox.append(message)
        return f"mem-{uuid.uuid4().hex[:12]}"

    def clear(self) -> None:
        self.outbox.clear()


class ConsoleEmailProvider:
    async def send(self, message: EmailMessage) -> str:
        # Development only — the body may contain one-time links.
        print(f"\n=== EMAIL to {message.to} :: {message.subject} ===\n{message.text}\n=== END EMAIL ===\n")  # noqa: T201
        return f"console-{uuid.uuid4().hex[:12]}"


class HttpEmailProvider:
    """Generic JSON email API (compatible with Resend/Postmark-style endpoints)."""

    def __init__(self, url: str, api_key: str, sender: str, timeout: float = 10.0) -> None:
        self.url, self.api_key, self.sender, self.timeout = url, api_key, sender, timeout
        self.client = httpx.AsyncClient(timeout=timeout)

    async def send(self, message: EmailMessage) -> str:
        try:
            resp = await self.client.post(
                self.url,
                json={"from": self.sender, "to": [message.to], "subject": message.subject,
                      "text": message.text, "html": message.html, "tags": message.tags},
                headers={"Authorization": f"Bearer {self.api_key}", "Idempotency-Key": message.idempotency_key},
            )
        except httpx.HTTPError as exc:
            raise EmailError(f"transport error: {type(exc).__name__}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise EmailError(f"provider status {resp.status_code}")
        if resp.status_code >= 400:
            raise EmailError(f"provider rejected message ({resp.status_code})", permanent=True)
        data = resp.json() if resp.content else {}
        return str(data.get("id") or data.get("MessageID") or uuid.uuid4().hex)


_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    global _provider
    if _provider is None:
        if settings.EMAIL_PROVIDER == "http":
            if not settings.EMAIL_API_URL or not settings.EMAIL_API_KEY:
                raise RuntimeError("EMAIL_API_URL and EMAIL_API_KEY are required for the http email provider")
            _provider = HttpEmailProvider(settings.EMAIL_API_URL, settings.EMAIL_API_KEY, settings.EMAIL_FROM)
        elif settings.EMAIL_PROVIDER == "memory":
            _provider = MemoryEmailProvider()
        else:
            _provider = ConsoleEmailProvider()
    return _provider


def set_email_provider(provider: EmailProvider | None) -> None:
    global _provider
    _provider = provider
