"""Transactional email adapters (plan §16.4). Provider details stay out of business services."""

from __future__ import annotations

import smtplib
import ssl
import uuid
from dataclasses import dataclass, field
from email.message import EmailMessage as MimeMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Protocol

import httpx
from anyio import to_thread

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
    """Transactional email over HTTPS: Resend-compatible APIs (default) or Brevo (`api_format="brevo"`)."""

    def __init__(self, url: str, api_key: str, sender: str, timeout: float = 10.0, api_format: str = "resend") -> None:
        self.url, self.api_key, self.sender, self.timeout = url, api_key, sender, timeout
        self.api_format = api_format
        self.client = httpx.AsyncClient(timeout=timeout)

    def request(self, message: EmailMessage) -> tuple[dict, dict[str, str]]:
        """The JSON body and headers for one message, in the configured API's format."""
        if self.api_format == "brevo":
            name, address = parseaddr(self.sender)
            sender = {"email": address, **({"name": name} if name else {})}
            body = {"sender": sender, "to": [{"email": message.to}], "subject": message.subject,
                    "textContent": message.text, "htmlContent": message.html,
                    "tags": [value for value in message.tags.values() if value]}
            return body, {"api-key": self.api_key, "accept": "application/json"}
        # Resend: tags are a list of {name, value}; names and values allow only letters, digits, _ and -.
        tags = [{"name": k, "value": "".join(c if c.isalnum() or c in "_-" else "_" for c in v)[:256]}
                for k, v in message.tags.items() if v]
        body = {"from": self.sender, "to": [message.to], "subject": message.subject,
                "text": message.text, "html": message.html, "tags": tags}
        return body, {"Authorization": f"Bearer {self.api_key}", "Idempotency-Key": message.idempotency_key}

    async def send(self, message: EmailMessage) -> str:
        body, headers = self.request(message)
        try:
            resp = await self.client.post(self.url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise EmailError(f"transport error: {type(exc).__name__}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise EmailError(f"provider status {resp.status_code}")
        if resp.status_code >= 400:
            raise EmailError(f"provider rejected message ({resp.status_code})", permanent=True)
        data = resp.json() if resp.content else {}
        return str(data.get("id") or data.get("messageId") or data.get("MessageID") or uuid.uuid4().hex)[:128]


class SmtpEmailProvider:
    """SMTP submission (e.g. Gmail: smtp.gmail.com:587 with STARTTLS and a Google App Password).

    smtplib is blocking, so each send runs in a worker thread (ADR-0011). TLS is always on and certificates are
    verified; credentials never leave this object. SMTP has no idempotency key, so the notification log's dedupe_key
    (checked before sending) is what stops duplicates.
    """

    def __init__(self, host: str, port: int, username: str, password: str, sender: str, *,
                 implicit_tls: bool = False, timeout: float = 15.0) -> None:
        self.host, self.port, self.username, self.password = host, port, username, password
        self.sender, self.implicit_tls, self.timeout = sender, implicit_tls, timeout

    async def send(self, message: EmailMessage) -> str:
        return await to_thread.run_sync(self._send_blocking, message)

    def _build(self, message: EmailMessage) -> tuple[MimeMessage, str]:
        domain = parseaddr(self.sender)[1].rpartition("@")[2] or "localhost"
        message_id = make_msgid(domain=domain)
        mime = MimeMessage()  # the default policy rejects CR/LF in headers (no header injection)
        mime["From"], mime["To"], mime["Subject"] = self.sender, message.to, message.subject
        mime["Date"], mime["Message-ID"] = formatdate(localtime=False, usegmt=True), message_id
        mime["X-PZ-Template"] = message.tags.get("template", "")
        mime.set_content(message.text)
        mime.add_alternative(message.html, subtype="html")
        return mime, message_id

    def _send_blocking(self, message: EmailMessage) -> str:
        mime, message_id = self._build(message)
        context = ssl.create_default_context()
        try:
            if self.implicit_tls:
                client: smtplib.SMTP = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=context)
            else:
                client = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
            with client:
                if not self.implicit_tls:
                    client.starttls(context=context)
                client.login(self.username, self.password)
                client.send_message(mime)
        except smtplib.SMTPRecipientsRefused as exc:
            raise EmailError("recipient refused by mail server", permanent=True) from exc
        except smtplib.SMTPAuthenticationError as exc:
            # A configuration problem, not the message's fault: keep it retryable so mail flows once it is fixed.
            log.error("smtp_auth_failed", host=self.host)
            raise EmailError("SMTP authentication failed (check SMTP_USERNAME / SMTP_PASSWORD)") from exc
        except smtplib.SMTPResponseException as exc:
            raise EmailError(f"SMTP status {exc.smtp_code}", permanent=500 <= exc.smtp_code < 600) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise EmailError(f"transport error: {type(exc).__name__}") from exc
        return message_id.strip("<>")[:128]


_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    global _provider
    if _provider is None:
        if settings.EMAIL_PROVIDER == "http":
            if not settings.EMAIL_API_URL or not settings.EMAIL_API_KEY:
                raise RuntimeError("EMAIL_API_URL and EMAIL_API_KEY are required for the http email provider")
            _provider = HttpEmailProvider(settings.EMAIL_API_URL, settings.EMAIL_API_KEY, settings.EMAIL_FROM,
                                          api_format=settings.EMAIL_API_FORMAT)
        elif settings.EMAIL_PROVIDER == "smtp":
            if not settings.SMTP_USERNAME or not settings.SMTP_PASSWORD:
                raise RuntimeError("SMTP_USERNAME and SMTP_PASSWORD are required for the smtp email provider")
            password = settings.SMTP_PASSWORD
            if settings.SMTP_HOST.endswith("gmail.com"):
                password = password.replace(" ", "")  # Google displays App Passwords in groups of four
            _provider = SmtpEmailProvider(settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_USERNAME.strip(),
                                          password, settings.EMAIL_FROM,
                                          implicit_tls=settings.SMTP_IMPLICIT_TLS)
        elif settings.EMAIL_PROVIDER == "memory":
            _provider = MemoryEmailProvider()
        else:
            _provider = ConsoleEmailProvider()
    return _provider


def set_email_provider(provider: EmailProvider | None) -> None:
    global _provider
    _provider = provider
