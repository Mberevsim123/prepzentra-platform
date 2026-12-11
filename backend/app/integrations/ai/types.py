"""Provider-neutral types for the AI gateway. Business code (agents, classification) depends only on these;
each adapter translates them to and from its provider's own request and response shapes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["user", "assistant", "tool"]
StopReason = Literal["end_turn", "tool_use", "max_tokens", "refusal", "other"]


class AIError(Exception):
    """Base class. `retryable` tells the gateway whether another attempt or provider may succeed."""

    retryable = False


class AITransientError(AIError):
    """Timeouts, 429s, 5xx and overloads: retry with back-off, then fall back to the next provider."""

    retryable = True


class AIPermanentError(AIError):
    """Bad request, authentication or unsupported model: do not retry this provider for this call."""


class AIUnavailableError(AIError):
    """No provider is configured, enabled or healthy."""


def to_wire(name: str) -> str:
    """Provider-safe tool name. Our names use dots (`catalogue.search`); Anthropic only accepts [A-Za-z0-9_-], and some
    models read a dot as a namespace and drop the prefix. `__` never occurs in registered names (enforced)."""
    return name.replace(".", "__")


def from_wire(name: str) -> str:
    return name.replace("__", ".")


def resolve_tool_name(returned: str, offered: list[ToolSpec] | None) -> str:
    """Map a model's tool name back to ours. Models sometimes alter separators (`my__orders` → `my_orders`,
    `finance.work_queue` → `work_queue` is NOT accepted). Only names that were offered in this request can match;
    anything else is returned as-is so the policy layer refuses it as an unknown tool."""
    if not offered:
        return from_wire(returned)
    names = [t.name for t in offered]
    if returned in names:
        return returned
    if from_wire(returned) in names:
        return from_wire(returned)
    key = "".join(ch for ch in returned.lower() if ch.isalnum())
    matches = [n for n in names if "".join(ch for ch in n if ch.isalnum()) == key]
    return matches[0] if len(matches) == 1 else from_wire(returned)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]  # JSON Schema (object); additionalProperties false


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class Message:
    """One conversation turn.

    - user: `text`
    - assistant: `text` and/or `tool_calls`; `native` keeps the provider's raw content (e.g. Anthropic
      thinking blocks) so the same provider can replay it unchanged on the next request
    - tool: `tool_call_id`, `text` (the tool result), `is_error`
    """

    role: Role
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    is_error: bool = False
    native: dict[str, Any] | None = None  # {"provider": name, "content": [...]}

    def to_json(self) -> dict[str, Any]:
        return {
            "role": self.role, "text": self.text, "tool_call_id": self.tool_call_id, "is_error": self.is_error,
            "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in self.tool_calls],
            "native": self.native,
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Message:
        return cls(role=d["role"], text=d.get("text") or "", tool_call_id=d.get("tool_call_id"),
                   is_error=bool(d.get("is_error")), native=d.get("native"),
                   tool_calls=[ToolCall(c["id"], c["name"], c.get("arguments") or {}) for c in d.get("tool_calls") or []])


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class Completion:
    provider: str
    model: str
    text: str
    tool_calls: list[ToolCall]
    stop_reason: StopReason
    usage: Usage
    native: dict[str, Any] | None = None  # raw assistant content for same-provider replay
    cost_usd: float = 0.0

    def as_message(self) -> Message:
        return Message(role="assistant", text=self.text, tool_calls=list(self.tool_calls), native=self.native)


@dataclass(frozen=True)
class CompletionRequest:
    system: str
    messages: list[Message]
    tools: list[ToolSpec] = field(default_factory=list)
    max_tokens: int = 4096
    effort: Literal["low", "medium", "high"] = "medium"


class StreamSink(Protocol):
    """Receives an answer as it is generated. `reset()` discards text already sent (the gateway switched provider)."""

    async def delta(self, text: str) -> None: ...

    async def reset(self) -> None: ...
