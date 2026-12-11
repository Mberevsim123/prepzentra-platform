"""Transactional SMS adapters. Provider details stay out of business services (same shape as email)."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)

_DIGITS = re.compile(r"\D+")


class SmsError(Exception):
    def __init__(self, message: str, *, permanent: bool = False) -> None:
        super().__init__(message)
        self.permanent = permanent


@dataclass
class SmsMessage:
    to: str  # international format without "+", e.g. 2348012345678
    text: str
    idempotency_key: str


def normalise_phone(raw: str | None, country_code: str | None = None) -> str | None:
    """Return the number in international digits-only form, or None if it cannot be a real mobile number.

    "+234 801 234 5678", "2348012345678" and "08012345678" all become "2348012345678".
    """
    if not raw:
        return None
    cc = country_code or settings.SMS_DEFAULT_COUNTRY_CODE
    digits = _DIGITS.sub("", raw)
    if raw.strip().startswith("+") or digits.startswith(cc):
        number = digits
    elif digits.startswith("0"):
        number = cc + digits[1:]
    else:
        return None
    return number if 10 <= len(number) <= 15 else None


class SmsProvider(Protocol):
    async def send(self, message: SmsMessage) -> str: ...


class MemorySmsProvider:
    """Deterministic in-memory provider for tests."""

    def __init__(self) -> None:
        self.outbox: list[SmsMessage] = []
        self.fail_next: int = 0

    async def send(self, message: SmsMessage) -> str:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise SmsError("simulated provider outage")
        self.outbox.append(message)
        return f"mem-{uuid.uuid4().hex[:12]}"

    def clear(self) -> None:
        self.outbox.clear()


class ConsoleSmsProvider:
    async def send(self, message: SmsMessage) -> str:
        print(f"\n=== SMS to {message.to} ===\n{message.text}\n=== END SMS ===\n")  # noqa: T201  (development only)
        return f"console-{uuid.uuid4().hex[:12]}"


class TermiiSmsProvider:
    """Termii messaging API (https://developers.termii.com/messaging-api): POST {base}/api/sms/send."""

    def __init__(self, base_url: str, api_key: str, sender_id: str, channel: str, timeout: float = 10.0) -> None:
        self.url = base_url.rstrip("/") + "/api/sms/send"
        self.api_key, self.sender_id, self.channel = api_key, sender_id, channel
        self.client = httpx.AsyncClient(timeout=timeout)

    async def send(self, message: SmsMessage) -> str:
        body = {"api_key": self.api_key, "to": message.to, "from": self.sender_id, "sms": message.text,
                "type": "plain", "channel": self.channel}
        try:
            resp = await self.client.post(self.url, json=body)
        except httpx.HTTPError as exc:
            raise SmsError(f"transport error: {type(exc).__name__}") from exc
        if resp.status_code >= 500 or resp.status_code == 429:
            raise SmsError(f"provider status {resp.status_code}")
        if resp.status_code in (401, 403):
            log.error("termii_auth_failed", status=resp.status_code)
            raise SmsError(f"provider refused credentials ({resp.status_code})")  # retryable: config, not message
        if resp.status_code >= 400:
            raise SmsError(f"provider rejected message ({resp.status_code})", permanent=True)
        try:
            data = resp.json()
        except ValueError:
            data = {}
        message_id = data.get("message_id") or data.get("message_id_str")
        if not message_id:
            raise SmsError("provider did not accept the message", permanent=True)
        return str(message_id)[:128]


_provider: SmsProvider | None = None


def sms_enabled() -> bool:
    return settings.SMS_PROVIDER != "none"


def get_sms_provider() -> SmsProvider:
    global _provider
    if _provider is None:
        if settings.SMS_PROVIDER == "termii":
            if not settings.TERMII_API_KEY:
                raise RuntimeError("TERMII_API_KEY is required for the termii SMS provider")
            _provider = TermiiSmsProvider(settings.TERMII_BASE_URL, settings.TERMII_API_KEY,
                                          settings.TERMII_SENDER_ID, settings.TERMII_CHANNEL)
        elif settings.SMS_PROVIDER == "memory":
            _provider = MemorySmsProvider()
        else:
            _provider = ConsoleSmsProvider()
    return _provider


def set_sms_provider(provider: SmsProvider | None) -> None:
    global _provider
    _provider = provider
