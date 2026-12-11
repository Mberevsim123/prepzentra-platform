"""Provider-independent AI adapter (plan §19.2–19.3). The model never receives credentials, database handles
or tools — it only receives text and returns text, which callers treat as untrusted."""

from __future__ import annotations

import asyncio
from typing import Protocol

import httpx

from app.core.config import settings


class AIUnavailable(Exception):
    pass


class AIProvider(Protocol):
    name: str

    async def complete(self, *, system: str, prompt: str, max_tokens: int = 400) -> str: ...


class NullAIProvider:
    name = "null"

    async def complete(self, *, system: str, prompt: str, max_tokens: int = 400) -> str:
        raise AIUnavailable("no AI provider configured")


class HttpAIProvider:
    """Generic JSON completion endpoint (configure `AI_API_URL`); bounded timeout and limited retries."""

    name = "http"

    def __init__(self, url: str, api_key: str, timeout: float, retries: int = 1) -> None:
        self.url, self.api_key, self.timeout, self.retries = url, api_key, timeout, retries
        self.client = httpx.AsyncClient(timeout=timeout)

    async def complete(self, *, system: str, prompt: str, max_tokens: int = 400) -> str:
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                resp = await self.client.post(self.url, json={"system": system, "prompt": prompt, "max_tokens": max_tokens},
                                              headers={"Authorization": f"Bearer {self.api_key}"})
                if resp.status_code >= 500 or resp.status_code == 429:
                    raise AIUnavailable(f"status {resp.status_code}")
                resp.raise_for_status()
                return str(resp.json().get("text", ""))[:8000]
            except (httpx.HTTPError, AIUnavailable) as exc:
                last = exc
                await asyncio.sleep(min(2 ** attempt, 4))
        raise AIUnavailable(str(last))


class GatewayTextProvider:
    """Single-shot text completion through the multi-provider gateway (fallback, breakers, accounting)."""

    name = "gateway"

    async def complete(self, *, system: str, prompt: str, max_tokens: int = 400) -> str:
        from app.integrations.ai.gateway import get_gateway
        from app.integrations.ai.types import AIError, CompletionRequest, Message

        try:
            result = await get_gateway().complete(CompletionRequest(
                system=system, messages=[Message(role="user", text=prompt)], max_tokens=max_tokens, effort="low"))
        except AIError as exc:
            raise AIUnavailable(str(exc)) from exc
        return result.text[:8000]


_provider: AIProvider | None = None


def get_ai_provider() -> AIProvider:
    global _provider
    if _provider is None:
        if settings.AI_PROVIDER == "gateway":
            _provider = GatewayTextProvider()
        elif settings.AI_PROVIDER == "http" and settings.AI_API_URL and settings.AI_API_KEY:
            _provider = HttpAIProvider(settings.AI_API_URL, settings.AI_API_KEY, settings.AI_TIMEOUT_SECONDS)
        else:
            _provider = NullAIProvider()
    return _provider


def set_ai_provider(provider: AIProvider | None) -> None:
    global _provider
    _provider = provider
