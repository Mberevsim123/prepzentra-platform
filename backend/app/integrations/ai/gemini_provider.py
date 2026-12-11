"""Google Gemini adapter (`generateContent` REST API with function declarations).

Gemini returns `thoughtSignature` values on parts that must be sent back unchanged with function calls, so the raw
model `parts` are kept (`native`) and replayed verbatim to Gemini, like Anthropic thinking blocks."""

from __future__ import annotations

import uuid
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

_STOP = {"STOP": "end_turn", "MAX_TOKENS": "max_tokens", "SAFETY": "refusal", "RECITATION": "refusal",
         "PROHIBITED_CONTENT": "refusal", "BLOCKLIST": "refusal", "SPII": "refusal"}
_UNSUPPORTED_SCHEMA_KEYS = {"additionalProperties", "$schema", "$id", "examples", "default"}


def _gemini_schema(schema: Any) -> Any:
    """Gemini's `parameters` accept an OpenAPI subset: drop keywords it rejects, recursively."""
    if isinstance(schema, dict):
        return {k: _gemini_schema(v) for k, v in schema.items() if k not in _UNSUPPORTED_SCHEMA_KEYS}
    if isinstance(schema, list):
        return [_gemini_schema(v) for v in schema]
    return schema


class GeminiProvider:
    name = "gemini"

    def __init__(self, *, api_key: str, model: str, base_url: str, timeout: float, retries: int = 2,
                 client: httpx.AsyncClient | None = None) -> None:
        self.model, self.retries = model, retries
        self.url = f"{base_url.rstrip('/')}/v1beta/models/{model}:generateContent"
        self.headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        self.client = client or httpx.AsyncClient(timeout=timeout)

    @classmethod
    def _contents(cls, messages: list[Message]) -> list[dict[str, Any]]:
        names: dict[str, str] = {}
        out: list[dict[str, Any]] = []
        pending: list[dict[str, Any]] = []

        def flush() -> None:
            if pending:
                out.append({"role": "user", "parts": list(pending)})
                pending.clear()

        for m in messages:
            if m.role == "tool":
                pending.append({"functionResponse": {
                    "name": to_wire(names.get(m.tool_call_id or "", "tool")),
                    "response": {"error" if m.is_error else "content": m.text or "(empty)"}}})
                continue
            flush()
            if m.role == "user":
                out.append({"role": "user", "parts": [{"text": m.text}]})
                continue
            for c in m.tool_calls:
                names[c.id] = c.name
            if m.native and m.native.get("provider") == cls.name:
                out.append({"role": "model", "parts": m.native["content"]})
            else:
                parts: list[dict[str, Any]] = [{"text": m.text}] if m.text else []
                parts += [{"functionCall": {"name": to_wire(c.name), "args": c.arguments}} for c in m.tool_calls]
                out.append({"role": "model", "parts": parts or [{"text": "(no output)"}]})
        flush()
        return out

    async def complete(self, req: CompletionRequest, sink: StreamSink | None = None) -> Completion:
        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": req.system}]},
            "contents": self._contents(req.messages),
            "generationConfig": {"maxOutputTokens": req.max_tokens},
        }
        if req.tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": to_wire(t.name), "description": t.description, "parameters": _gemini_schema(t.input_schema)}
                for t in req.tools]}]
        if sink is not None:
            data = await self._stream(body, sink)
        else:
            data = await post_json(self.client, self.name, self.url, json=body, headers=self.headers, retries=self.retries)
        candidates = data.get("candidates") or []
        if not candidates:
            # Prompt blocked before generation (promptFeedback.blockReason): treat as a refusal.
            return Completion(provider=self.name, model=self.model, text="", tool_calls=[], stop_reason="refusal",
                              usage=Usage(int((data.get("usageMetadata") or {}).get("promptTokenCount") or 0), 0))
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        if not isinstance(parts, list):
            raise AIPermanentError("gemini: unexpected response shape")
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
        calls = []
        for p in parts:
            fc = p.get("functionCall") if isinstance(p, dict) else None
            if fc:
                calls.append(ToolCall(str(fc.get("id") or f"gem_{uuid.uuid4().hex[:16]}"), resolve_tool_name(str(fc.get("name")), req.tools),
                                      fc.get("args") if isinstance(fc.get("args"), dict) else {}))
        meta = data.get("usageMetadata") or {}
        out_tokens = int(meta.get("candidatesTokenCount") or 0) + int(meta.get("thoughtsTokenCount") or 0)
        stop = "tool_use" if calls else _STOP.get(cand.get("finishReason") or "", "other")
        return Completion(provider=self.name, model=self.model, text=text, tool_calls=calls,
                          stop_reason=stop,  # type: ignore[arg-type]
                          usage=Usage(int(meta.get("promptTokenCount") or 0), out_tokens),
                          native={"provider": self.name, "content": parts})

    async def _stream(self, body: dict[str, Any], sink: StreamSink) -> dict[str, Any]:
        """streamGenerateContent (SSE): text parts go to the sink as they arrive; all parts are merged into one
        response shaped like generateContent, so parsing (and native replay with thought signatures) is unchanged."""
        url = self.url.replace(":generateContent", ":streamGenerateContent") + "?alt=sse"
        parts: list[dict[str, Any]] = []
        finish, usage, blocked = None, {}, None
        async for event in stream_sse(self.client, self.name, url, json=body, headers=self.headers, retries=self.retries):
            usage = event.get("usageMetadata") or usage
            blocked = (event.get("promptFeedback") or {}).get("blockReason") or blocked
            for cand in event.get("candidates") or []:
                finish = cand.get("finishReason") or finish
                for part in (cand.get("content") or {}).get("parts") or []:
                    if isinstance(part, dict) and part.get("text") and not part.get("thought"):
                        await sink.delta(part["text"])
                    parts.append(part)
        if not parts and blocked:
            return {"promptFeedback": {"blockReason": blocked}, "usageMetadata": usage}
        return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": finish}], "usageMetadata": usage}
