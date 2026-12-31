"""Multi-provider AI gateway: ordered fallback, per-provider circuit breakers, stickiness and cost accounting.

- Providers are tried in `AI_PROVIDER_ORDER`; providers without a key are not built.
- A provider whose circuit is open (after `AI_CIRCUIT_FAILURES` consecutive failures) is skipped until the
  cool-down passes, then given one trial call (half-open).
- `prefer` puts one provider first (used to keep a task on the provider that started it, because thinking
  blocks and Gemini thought signatures only replay on their own model); the others remain as fallbacks.
- Permanent errors (bad request, auth) do not open the circuit for transient reasons but do move on to the next
  provider for this call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.config import settings
from app.core.logging import get_logger
from app.integrations.ai.types import (
    AIError,
    AIUnavailableError,
    Completion,
    CompletionRequest,
)

log = get_logger(__name__)


class ChatProvider(Protocol):
    name: str
    model: str

    async def complete(self, req: CompletionRequest, sink: Any = None) -> Completion: ...


@dataclass
class Breaker:
    failures: int = 0
    opened_at: float | None = None

    def available(self, now: float) -> bool:
        return self.opened_at is None or now - self.opened_at >= settings.AI_CIRCUIT_COOLDOWN_SECONDS

    def success(self) -> None:
        self.failures, self.opened_at = 0, None

    def failure(self, now: float) -> None:
        self.failures += 1
        if self.failures >= settings.AI_CIRCUIT_FAILURES:
            self.opened_at = now


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = settings.AI_PRICES_PER_MTOK.get(model, settings.AI_DEFAULT_PRICE_PER_MTOK)
    return round((input_tokens * price_in + output_tokens * price_out) / 1_000_000, 6)


@dataclass
class Gateway:
    providers: list[ChatProvider]
    breakers: dict[str, Breaker] = field(default_factory=dict)

    def status(self) -> list[dict[str, object]]:
        now = time.monotonic()
        return [{"provider": p.name, "model": p.model,
                 "circuit": "closed" if (b := self.breakers.get(p.name, Breaker())).opened_at is None
                 else ("half-open" if b.available(now) else "open"),
                 "consecutive_failures": b.failures} for p in self.providers]

    async def complete(self, req: CompletionRequest, *, prefer: str | None = None, sink: Any = None,
                       exclude: str | None = None) -> Completion:
        """`sink` (optional) receives the answer while it is generated; on a fallback it is reset first.
        `exclude` is a provider that must not be used, even as a fallback (independent checking)."""
        if not self.providers:
            raise AIUnavailableError("No AI provider is configured.")
        ordered = sorted((p for p in self.providers if p.name != exclude), key=lambda p: p.name != prefer)  # stable
        if not ordered:
            raise AIUnavailableError("No second AI provider is configured.")
        errors: list[str] = []
        for p in ordered:
            breaker = self.breakers.setdefault(p.name, Breaker())
            now = time.monotonic()
            if not breaker.available(now):
                errors.append(f"{p.name}: circuit open")
                continue
            started = time.perf_counter()
            try:
                result = await (p.complete(req, sink) if sink is not None else p.complete(req))
            except AIError as exc:
                breaker.failure(time.monotonic())
                if sink is not None:
                    await sink.reset()  # anything this provider streamed is discarded before the next one
                errors.append(str(exc)[:120])
                log.warning("ai_provider_failed", provider=p.name, retryable=exc.retryable, error=str(exc)[:200])
                continue
            breaker.success()
            result.cost_usd = cost_usd(result.model, result.usage.input_tokens, result.usage.output_tokens)
            log.info("ai_completion", provider=p.name, model=result.model, stop=result.stop_reason,
                     input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens,
                     duration_ms=round((time.perf_counter() - started) * 1000, 1))
            return result
        raise AIUnavailableError("All AI providers failed: " + "; ".join(errors))


def build_providers() -> list[ChatProvider]:
    from app.integrations.ai.anthropic_provider import AnthropicProvider
    from app.integrations.ai.gemini_provider import GeminiProvider
    from app.integrations.ai.openai_provider import OpenAICompatibleProvider

    s = settings
    timeout, retries = s.AI_REQUEST_TIMEOUT_SECONDS, s.AI_REQUEST_RETRIES
    factories = {
        "anthropic": lambda: s.ANTHROPIC_API_KEY and AnthropicProvider(
            api_key=s.ANTHROPIC_API_KEY, model=s.ANTHROPIC_MODEL, timeout=timeout, max_retries=retries,
            refusal_fallbacks=s.ANTHROPIC_REFUSAL_FALLBACKS),
        "openai": lambda: s.OPENAI_API_KEY and OpenAICompatibleProvider(
            name="openai", api_key=s.OPENAI_API_KEY, model=s.OPENAI_MODEL, base_url=s.OPENAI_BASE_URL,
            timeout=timeout, retries=retries),
        "groq": lambda: s.GROQ_API_KEY and OpenAICompatibleProvider(
            name="groq", api_key=s.GROQ_API_KEY, model=s.GROQ_MODEL, base_url=s.GROQ_BASE_URL,
            timeout=timeout, retries=retries),
        "gemini": lambda: s.GEMINI_API_KEY and GeminiProvider(
            api_key=s.GEMINI_API_KEY, model=s.GEMINI_MODEL, base_url=s.GEMINI_BASE_URL,
            timeout=timeout, retries=retries),
    }
    out: list[ChatProvider] = []
    for name in (n.strip().lower() for n in s.AI_PROVIDER_ORDER.split(",")):
        if name in factories and (p := factories[name]()):
            out.append(p)
    return out


_gateway: Gateway | None = None


def get_gateway() -> Gateway:
    global _gateway
    if _gateway is None:
        _gateway = Gateway(build_providers())
    return _gateway


def set_gateway(gateway: Gateway | None) -> None:
    """Tests (and reconfiguration) replace the process-wide gateway."""
    global _gateway
    _gateway = gateway
