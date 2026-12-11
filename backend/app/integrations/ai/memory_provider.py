"""Scripted provider for tests and local development without API keys. Each call pops the next scripted reply
(or calls a function with the request), and every request is recorded for assertions."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from app.integrations.ai.types import AIError, Completion, CompletionRequest, ToolCall, Usage

Reply = Completion | AIError | Callable[[CompletionRequest], Completion]


def reply(text: str = "", *, tools: list[tuple[str, dict[str, Any]]] | None = None, stop: str | None = None,
          tokens: tuple[int, int] = (100, 50), provider: str = "memory", model: str = "memory-1") -> Completion:
    calls = [ToolCall(f"call_{uuid.uuid4().hex[:12]}_{i}", name, args) for i, (name, args) in enumerate(tools or [])]
    return Completion(provider=provider, model=model, text=text, tool_calls=calls,
                      stop_reason=stop or ("tool_use" if calls else "end_turn"),  # type: ignore[arg-type]
                      usage=Usage(*tokens))


class MemoryProvider:
    def __init__(self, script: list[Reply] | None = None, *, name: str = "memory", model: str = "memory-1") -> None:
        self.name, self.model = name, model
        self.script: list[Reply] = list(script or [])
        self.requests: list[CompletionRequest] = []

    async def complete(self, req: CompletionRequest, sink: Any = None) -> Completion:
        self.requests.append(req)
        if not self.script:
            return reply("Done.", provider=self.name, model=self.model)
        nxt = self.script.pop(0)
        if isinstance(nxt, AIError):
            raise nxt
        result = nxt(req) if callable(nxt) else nxt
        result.provider = self.name
        if sink is not None and result.text:  # emulate a provider streaming in small chunks
            for i in range(0, len(result.text), 12):
                await sink.delta(result.text[i:i + 12])
        return result
