"""OpenAI-compatible Chat Completions adapter, used for OpenAI and for Groq (its API is OpenAI-compatible:
same request and response shapes at `https://api.groq.com/openai/v1`)."""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.integrations.ai.http_common import post_json, stream_sse
from app.integrations.ai.types import (
    AIPermanentError,
    Completion,
    CompletionRequest,
    Message,
    StreamSink,
    ToolCall,
    Usage,
    resolve_tool_name,
    to_wire,
)

_STOP = {"stop": "end_turn", "tool_calls": "tool_use", "function_call": "tool_use", "length": "max_tokens",
         "content_filter": "refusal"}


class OpenAICompatibleProvider:
    def __init__(self, *, name: str, api_key: str, model: str, base_url: str, timeout: float, retries: int = 2,
                 client: httpx.AsyncClient | None = None) -> None:
        self.name, self.model, self.retries = name, model, retries
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self.client = client or httpx.AsyncClient(timeout=timeout)

    @staticmethod
    def _messages(system: str, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m.role == "user":
                out.append({"role": "user", "content": m.text})
            elif m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id,
                            "content": (("ERROR: " if m.is_error else "") + (m.text or "(empty)"))})
            else:
                msg: dict[str, Any] = {"role": "assistant", "content": m.text or None}
                if m.tool_calls:
                    msg["tool_calls"] = [{"id": c.id, "type": "function",
                                          "function": {"name": to_wire(c.name), "arguments": json.dumps(c.arguments)}}
                                         for c in m.tool_calls]
                out.append(msg)
        return out

    async def complete(self, req: CompletionRequest, sink: StreamSink | None = None) -> Completion:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": self._messages(req.system, req.messages),
            "max_completion_tokens": req.max_tokens,
        }
        if req.tools:
            body["tools"] = [{"type": "function", "function": {"name": to_wire(t.name), "description": t.description,
                                                               "parameters": t.input_schema}} for t in req.tools]
            body["tool_choice"] = "auto"
        if sink is not None:
            return await self._stream(req, body, sink)
        data = await post_json(self.client, self.name, self.url, json=body, headers=self.headers, retries=self.retries)
        try:
            choice = data["choices"][0]
            msg = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIPermanentError(f"{self.name}: unexpected response shape") from exc
        calls: list[ToolCall] = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {"__invalid_json__": True}  # the policy layer rejects it as invalid input
            calls.append(ToolCall(str(c.get("id")), resolve_tool_name(str(fn.get("name")), req.tools), args if isinstance(args, dict) else {}))
        u = data.get("usage") or {}
        return Completion(
            provider=self.name, model=str(data.get("model") or self.model), text=msg.get("content") or "",
            tool_calls=calls, stop_reason=_STOP.get(choice.get("finish_reason") or "", "other"),  # type: ignore[arg-type]
            usage=Usage(int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)),
        )

    async def _stream(self, req: CompletionRequest, body: dict[str, Any], sink: StreamSink) -> Completion:
        """Chat Completions streaming: text deltas go to the sink; tool-call fragments are assembled by index."""
        body = {**body, "stream": True}
        if self.name == "openai":
            body["stream_options"] = {"include_usage": True}
        text, finish, model = [], "", self.model
        calls: dict[int, dict[str, str]] = {}
        usage: dict[str, Any] = {}
        async for event in stream_sse(self.client, self.name, self.url, json=body, headers=self.headers, retries=self.retries):
            model = str(event.get("model") or model)
            usage = event.get("usage") or (event.get("x_groq") or {}).get("usage") or usage
            for choice in event.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    text.append(delta["content"])
                    await sink.delta(delta["content"])
                for tc in delta.get("tool_calls") or []:
                    slot = calls.setdefault(int(tc.get("index", 0)), {"id": "", "name": "", "arguments": ""})
                    slot["id"] = tc.get("id") or slot["id"]
                    fn = tc.get("function") or {}
                    slot["name"] += fn.get("name") or ""
                    slot["arguments"] += fn.get("arguments") or ""
                finish = choice.get("finish_reason") or finish
        tool_calls = []
        for _, c in sorted(calls.items()):
            try:
                args = json.loads(c["arguments"] or "{}")
            except ValueError:
                args = {"__invalid_json__": True}
            tool_calls.append(ToolCall(c["id"] or f"call_{len(tool_calls)}", resolve_tool_name(c["name"], req.tools),
                                       args if isinstance(args, dict) else {}))
        return Completion(provider=self.name, model=model, text="".join(text), tool_calls=tool_calls,
                          stop_reason=_STOP.get(finish, "tool_use" if tool_calls else "other"),  # type: ignore[arg-type]
                          usage=Usage(int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)))
