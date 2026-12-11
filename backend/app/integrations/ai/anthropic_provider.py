"""Claude adapter (official `anthropic` SDK, Messages API with client-defined tools).

- Default model `claude-opus-5-5`. Thinking is adaptive (on by default for this model), so `thinking` is omitted
  and depth is set with `output_config.effort`, explicitly.
- `tool_choice` stays `auto`: forced tool choice returns a 400 on current models.
- Refusal fallbacks: server-side (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`) unless disabled.
  A final `stop_reason == "refusal"` means the whole chain declined; we surface it as a refusal, not an error.
- Assistant content is kept verbatim (`native`) and replayed unchanged on the next request, including thinking and
  `fallback` blocks, as the API requires; it is never shown to users or stored outside the task conversation.
- The SDK retries transient failures itself (`max_retries`), so this adapter does not add a retry loop.
"""

from __future__ import annotations

from typing import Any

import anthropic

from app.integrations.ai.types import (
    AIPermanentError,
    AITransientError,
    Completion,
    CompletionRequest,
    Message,
    StreamSink,
    ToolCall,
    Usage,
    resolve_tool_name,
    to_wire,
)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_STOP = {"end_turn": "end_turn", "tool_use": "tool_use", "max_tokens": "max_tokens", "refusal": "refusal"}


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, *, api_key: str, model: str, timeout: float, max_retries: int = 2,
                 refusal_fallbacks: bool = True, client: anthropic.AsyncAnthropic | None = None) -> None:
        self.model = model
        self.refusal_fallbacks = refusal_fallbacks
        self.client = client or anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=max_retries)

    # ------------------------------------------------------------------ request mapping
    @staticmethod
    def _messages(messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        pending_results: list[dict[str, Any]] = []

        def flush() -> None:
            # All results for one assistant turn go back in ONE user message (keeps parallel tool use working).
            if pending_results:
                out.append({"role": "user", "content": list(pending_results)})
                pending_results.clear()

        for m in messages:
            if m.role == "tool":
                pending_results.append({"type": "tool_result", "tool_use_id": m.tool_call_id,
                                        "content": m.text or "(empty)", "is_error": m.is_error})
                continue
            flush()
            if m.role == "user":
                out.append({"role": "user", "content": m.text})
            elif m.native and m.native.get("provider") == AnthropicProvider.name:
                out.append({"role": "assistant", "content": m.native["content"]})  # verbatim replay
            else:  # a turn produced by another provider: rebuild neutral text + tool_use blocks
                blocks: list[dict[str, Any]] = []
                if m.text:
                    blocks.append({"type": "text", "text": m.text})
                blocks += [{"type": "tool_use", "id": c.id, "name": to_wire(c.name), "input": c.arguments} for c in m.tool_calls]
                out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "(no output)"}]})
        flush()
        return out

    # ------------------------------------------------------------------ call
    async def complete(self, req: CompletionRequest, sink: StreamSink | None = None) -> Completion:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": req.max_tokens,
            "system": req.system,
            "messages": self._messages(req.messages),
            "output_config": {"effort": req.effort},
        }
        if req.tools:
            params["tools"] = [{"name": to_wire(t.name), "description": t.description, "input_schema": t.input_schema}
                               for t in req.tools]
        try:
            if sink is not None:  # stream the visible text as it is written; the final message is parsed as usual
                manager = (self.client.beta.messages.stream(**params, betas=[FALLBACK_BETA], fallbacks="default")
                           if self.refusal_fallbacks else self.client.messages.stream(**params))
                async with manager as stream:
                    async for text in stream.text_stream:
                        await sink.delta(text)
                    resp = await stream.get_final_message()
            elif self.refusal_fallbacks:
                resp = await self.client.beta.messages.create(**params, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                resp = await self.client.messages.create(**params)
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APITimeoutError,
                anthropic.APIConnectionError) as exc:
            raise AITransientError(f"anthropic: {type(exc).__name__}") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code in (408, 409, 429) or exc.status_code >= 500:
                raise AITransientError(f"anthropic: HTTP {exc.status_code}") from exc
            raise AIPermanentError(f"anthropic: HTTP {exc.status_code}") from exc

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, resolve_tool_name(b.name, req.tools), dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
        u = resp.usage
        usage = Usage(
            input_tokens=(u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
            + (getattr(u, "cache_creation_input_tokens", 0) or 0),
            output_tokens=u.output_tokens or 0,
        )
        return Completion(
            provider=self.name, model=resp.model, text=text, tool_calls=calls,
            stop_reason=_STOP.get(resp.stop_reason or "", "other"),  # type: ignore[arg-type]
            usage=usage,
            native={"provider": self.name, "content": [b.to_dict(mode="json") for b in resp.content]},
        )
