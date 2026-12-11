"""AI gateway: the four provider adapters (request/response mapping, tool calls, usage, errors), fallback and
circuit breakers. No network: Claude is driven through the real SDK over a mock transport, the REST adapters
over httpx's MockTransport."""

from __future__ import annotations

import json
import re

import anthropic
import httpx
import httpx2
import pytest

from app.core.config import settings
from app.integrations.ai.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from app.integrations.ai.gateway import Gateway, cost_usd
from app.integrations.ai.gemini_provider import GeminiProvider
from app.integrations.ai.memory_provider import MemoryProvider, reply
from app.integrations.ai.openai_provider import OpenAICompatibleProvider
from app.integrations.ai.types import (
    AIPermanentError,
    AITransientError,
    AIUnavailableError,
    CompletionRequest,
    Message,
    ToolCall,
    ToolSpec,
)
from tests.db import run

TOOL = ToolSpec("catalogue.search", "Search materials", {"type": "object", "properties": {"query": {"type": "string"}},
                                                         "required": ["query"], "additionalProperties": False})


def _req(**kw) -> CompletionRequest:
    msgs = kw.pop("messages", [Message(role="user", text="Find JAMB packs")])
    return CompletionRequest(system="You are helpful.", messages=msgs, tools=[TOOL], **kw)


# ------------------------------------------------------------------------------------------------ Anthropic (SDK)
def _anthropic(handler) -> tuple[AnthropicProvider, list[dict]]:
    seen: list[dict] = []

    def wrapped(request: httpx2.Request) -> httpx2.Response:
        seen.append({"url": str(request.url), "headers": dict(request.headers), "body": json.loads(request.content)})
        return handler(request)

    client = anthropic.AsyncAnthropic(api_key="test-key", max_retries=0,
                                      http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(wrapped)))
    return AnthropicProvider(api_key="test-key", model="claude-opus-5-5", timeout=10, client=client), seen


CLAUDE_TOOL_TURN = {
    "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "tool_use",
    "stop_sequence": None,
    "content": [{"type": "thinking", "thinking": "", "signature": "sig-abc"},
                {"type": "text", "text": "Let me search."},
                {"type": "tool_use", "id": "toolu_01", "name": "catalogue__search", "input": {"query": "JAMB"}}],
    "usage": {"input_tokens": 120, "output_tokens": 40, "cache_read_input_tokens": 30},
}


def test_anthropic_request_shape_tool_parsing_and_usage():
    provider, seen = _anthropic(lambda r: httpx2.Response(200, json=CLAUDE_TOOL_TURN))
    out = run(provider.complete(_req(effort="medium")))
    body, headers = seen[0]["body"], seen[0]["headers"]
    assert body["model"] == "claude-opus-5-5" and body["output_config"] == {"effort": "medium"}
    assert "thinking" not in body and "tool_choice" not in body  # adaptive by default; auto tool choice
    assert body["tools"][0]["name"] == "catalogue__search" and body["tools"][0]["input_schema"]["required"] == ["query"]
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", t["name"]) for t in body["tools"])  # Anthropic's name rule
    assert body["fallbacks"] == "default" and FALLBACK_BETA in headers.get("anthropic-beta", "")
    assert out.stop_reason == "tool_use" and out.tool_calls == [ToolCall("toolu_01", "catalogue.search", {"query": "JAMB"})]
    assert out.text == "Let me search." and out.usage.input_tokens == 150 and out.usage.output_tokens == 40
    assert out.native["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}


def test_anthropic_replays_native_content_verbatim_and_groups_tool_results():
    first, _ = _anthropic(lambda r: httpx2.Response(200, json=CLAUDE_TOOL_TURN))
    turn = run(first.complete(_req())).as_message()
    final = {**CLAUDE_TOOL_TURN, "stop_reason": "end_turn", "content": [{"type": "text", "text": "Found 2."}]}
    provider, seen = _anthropic(lambda r: httpx2.Response(200, json=final))
    msgs = [Message(role="user", text="Find"), turn,
            Message(role="tool", tool_call_id="toolu_01", text="2 results"),
            Message(role="tool", tool_call_id="toolu_02", text="boom", is_error=True)]
    out = run(provider.complete(_req(messages=msgs)))
    sent = seen[0]["body"]["messages"]
    assert sent[1] == {"role": "assistant", "content": CLAUDE_TOOL_TURN["content"]}  # thinking block untouched
    assert sent[2]["role"] == "user" and [b["tool_use_id"] for b in sent[2]["content"]] == ["toolu_01", "toolu_02"]
    assert sent[2]["content"][1]["is_error"] is True and len(sent) == 3  # all results in ONE user message
    assert out.text == "Found 2." and out.stop_reason == "end_turn"


@pytest.mark.parametrize("status,exc", [(429, AITransientError), (529, AITransientError), (500, AITransientError),
                                        (400, AIPermanentError), (401, AIPermanentError)])
def test_anthropic_error_classes(status, exc):
    provider, _ = _anthropic(lambda r: httpx2.Response(status, json={"type": "error", "error": {"type": "x", "message": "m"}}))
    with pytest.raises(exc):
        run(provider.complete(_req()))


def test_anthropic_refusal_is_a_result_not_an_error():
    refusal = {**CLAUDE_TOOL_TURN, "stop_reason": "refusal", "content": []}
    provider, _ = _anthropic(lambda r: httpx2.Response(200, json=refusal))
    assert run(provider.complete(_req())).stop_reason == "refusal"


# ------------------------------------------------------------------------------------------------ OpenAI / Groq
def _openai(name: str, handler) -> tuple[OpenAICompatibleProvider, list[dict]]:
    seen: list[dict] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "auth": request.headers.get("authorization"),
                     "body": json.loads(request.content)})
        return handler(request)

    base = "https://api.groq.com/openai/v1" if name == "groq" else "https://api.openai.com/v1"
    p = OpenAICompatibleProvider(name=name, api_key="k", model="m-1", base_url=base, timeout=5, retries=1,
                                 client=httpx.AsyncClient(transport=httpx.MockTransport(wrapped)))
    return p, seen


OAI_TOOL = {"model": "m-1", "choices": [{"finish_reason": "tool_calls", "message": {
    "role": "assistant", "content": None, "tool_calls": [
        {"id": "call_9", "type": "function", "function": {"name": "catalogue__search", "arguments": "{\"query\": \"WAEC\"}"}}]}}],
    "usage": {"prompt_tokens": 80, "completion_tokens": 12}}


@pytest.mark.parametrize("name", ["openai", "groq"])
def test_openai_compatible_mapping(name):
    provider, seen = _openai(name, lambda r: httpx.Response(200, json=OAI_TOOL))
    msgs = [Message(role="user", text="hi"),
            Message(role="assistant", tool_calls=[ToolCall("call_1", "jobs.search", {"query": "NNPC"})]),
            Message(role="tool", tool_call_id="call_1", text="none", is_error=True)]
    out = run(provider.complete(_req(messages=msgs)))
    body = seen[0]["body"]
    assert seen[0]["url"].endswith("/chat/completions") and seen[0]["auth"] == "Bearer k"
    assert (name == "groq") == ("api.groq.com" in seen[0]["url"])
    assert body["messages"][0] == {"role": "system", "content": "You are helpful."}
    assert json.loads(body["messages"][2]["tool_calls"][0]["function"]["arguments"]) == {"query": "NNPC"}
    assert body["messages"][2]["tool_calls"][0]["function"]["name"] == "jobs__search"
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "call_1", "content": "ERROR: none"}
    assert body["tools"][0]["function"]["parameters"] == TOOL.input_schema and body["tool_choice"] == "auto"
    assert body["tools"][0]["function"]["name"] == "catalogue__search"
    assert out.tool_calls == [ToolCall("call_9", "catalogue.search", {"query": "WAEC"})]
    assert out.stop_reason == "tool_use" and out.usage.total == 92 and out.provider == name


def test_openai_retries_transient_then_succeeds_and_fails_fast_on_permanent():
    calls = {"n": 0}

    def flaky(r):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] == 1 else httpx.Response(200, json=OAI_TOOL)

    provider, _ = _openai("openai", flaky)
    assert run(provider.complete(_req())).tool_calls and calls["n"] == 2
    provider, seen = _openai("openai", lambda r: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(AIPermanentError):
        run(provider.complete(_req()))
    assert len(seen) == 1  # no retry on a permanent error


def test_openai_invalid_tool_json_is_marked_not_crashing():
    bad = json.loads(json.dumps(OAI_TOOL))
    bad["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{not json"
    provider, _ = _openai("openai", lambda r: httpx.Response(200, json=bad))
    assert run(provider.complete(_req())).tool_calls[0].arguments == {"__invalid_json__": True}


# ------------------------------------------------------------------------------------------------ Gemini
def test_gemini_mapping_schema_cleanup_and_signature_replay():
    seen: list[dict] = []
    resp = {"candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
        {"text": "Searching", "thoughtSignature": "ts1"},
        {"functionCall": {"name": "catalogue__search", "args": {"query": "NECO"}}}]}}],
        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 10, "thoughtsTokenCount": 5}}

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append({"url": str(r.url), "key": r.headers.get("x-goog-api-key"), "body": json.loads(r.content)})
        return httpx.Response(200, json=resp)

    p = GeminiProvider(api_key="g", model="gemini-x", base_url="https://generativelanguage.googleapis.com", timeout=5,
                       client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    out = run(p.complete(_req()))
    assert seen[0]["url"].endswith("/v1beta/models/gemini-x:generateContent") and seen[0]["key"] == "g"
    decl = seen[0]["body"]["tools"][0]["functionDeclarations"][0]
    assert "additionalProperties" not in decl["parameters"] and decl["parameters"]["required"] == ["query"]
    assert decl["name"] == "catalogue__search"
    assert out.stop_reason == "tool_use" and out.tool_calls[0].name == "catalogue.search"
    assert out.usage.input_tokens == 50 and out.usage.output_tokens == 15
    # replay: native parts (with thoughtSignature) go back unchanged; the tool result is matched by name
    msgs = [Message(role="user", text="q"), out.as_message(),
            Message(role="tool", tool_call_id=out.tool_calls[0].id, text="3 results")]
    run(p.complete(_req(messages=msgs)))
    contents = seen[1]["body"]["contents"]
    assert contents[1] == {"role": "model", "parts": resp["candidates"][0]["content"]["parts"]}
    assert contents[2]["parts"][0]["functionResponse"] == {"name": "catalogue__search", "response": {"content": "3 results"}}


def test_gemini_blocked_prompt_is_a_refusal():
    p = GeminiProvider(api_key="g", model="gemini-x", base_url="https://x", timeout=5,
                       client=httpx.AsyncClient(transport=httpx.MockTransport(
                           lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))))
    assert run(p.complete(_req())).stop_reason == "refusal"


# ------------------------------------------------------------------------------------------------ gateway
def test_gateway_falls_back_and_prefers_sticky_provider():
    a = MemoryProvider([AITransientError("down")], name="anthropic")
    b = MemoryProvider([reply("from b"), reply("again b")], name="openai")
    gw = Gateway([a, b])
    assert run(gw.complete(_req())).provider == "openai"
    out = run(gw.complete(_req(), prefer="openai"))  # sticky provider goes first
    assert out.provider == "openai" and len(a.requests) == 1


def test_gateway_circuit_opens_then_half_opens(monkeypatch):
    monkeypatch.setattr(settings, "AI_CIRCUIT_FAILURES", 2)
    monkeypatch.setattr(settings, "AI_CIRCUIT_COOLDOWN_SECONDS", 3600)
    a = MemoryProvider([AITransientError("x"), AITransientError("y"), reply("never")], name="anthropic")
    b = MemoryProvider([reply("1"), reply("2"), reply("3")], name="openai")
    gw = Gateway([a, b])
    for _ in range(3):
        assert run(gw.complete(_req())).provider == "openai"
    assert len(a.requests) == 2  # third call skipped: circuit open
    assert gw.status()[0]["circuit"] == "open"
    monkeypatch.setattr(settings, "AI_CIRCUIT_COOLDOWN_SECONDS", 0)
    assert run(gw.complete(_req())).provider == "anthropic"  # half-open trial succeeds and closes it
    assert gw.status()[0]["circuit"] == "closed"


def test_gateway_all_failed_and_unconfigured():
    with pytest.raises(AIUnavailableError):
        run(Gateway([]).complete(_req()))
    with pytest.raises(AIUnavailableError):
        run(Gateway([MemoryProvider([AIPermanentError("bad")])]).complete(_req()))


def test_costs_use_price_table_and_fail_safe_default():
    assert cost_usd("claude-opus-5-5", 1_000_000, 1_000_000) == 24.0
    hi_in, hi_out = settings.AI_DEFAULT_PRICE_PER_MTOK
    assert cost_usd("unknown-model", 1_000_000, 0) == hi_in


def test_tool_schemas_are_self_contained_and_names_are_wire_safe():
    import app.models  # noqa: F401
    from app.integrations.ai.types import from_wire, to_wire
    from app.modules.agents.tools import registry

    for tool in registry.all():
        schema = json.dumps(tool.spec().input_schema)
        assert "$ref" not in schema and "$defs" not in schema, tool.name  # Gemini rejects both
        assert re.fullmatch(r"[A-Za-z0-9_-]{1,64}", to_wire(tool.name)) and from_wire(to_wire(tool.name)) == tool.name
    with pytest.raises(ValueError):
        from app.modules.agents.tools import NoInput, Registry, Tool

        Registry().register(Tool(name="bad__name", description="x", input_model=NoInput, handler=None))  # type: ignore[arg-type]


def test_model_name_quirks_resolve_only_to_offered_tools():
    from app.integrations.ai.types import resolve_tool_name

    offered = [ToolSpec("my.orders", "x", {}), ToolSpec("finance.work_queue", "x", {})]
    assert resolve_tool_name("my__orders", offered) == "my.orders"
    assert resolve_tool_name("my_orders", offered) == "my.orders"            # Gemini collapsed the separator
    assert resolve_tool_name("finance.work_queue", offered) == "finance.work_queue"
    assert resolve_tool_name("work_queue", offered) == "work_queue"          # namespace dropped: not guessed
    assert resolve_tool_name("orders__lookup", offered) == "orders.lookup"  # not offered: policy refuses it


# ------------------------------------------------------------------------------------------------ streaming
class Sink:
    def __init__(self) -> None:
        self.deltas: list[str] = []
        self.resets = 0

    async def delta(self, text: str) -> None:
        self.deltas.append(text)

    async def reset(self) -> None:
        self.resets += 1


def _sse(*events: dict, done: bool = False) -> bytes:
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + ("data: [DONE]\n\n" if done else "")
    return body.encode()


def test_anthropic_streams_text_and_returns_the_complete_message():
    def handler(request):
        def ev(kind, **data):
            return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"
        msg = {**CLAUDE_TOOL_TURN, "content": [], "stop_reason": None, "usage": {"input_tokens": 120, "output_tokens": 1}}
        body = (ev("message_start", message=msg)
                + ev("content_block_start", index=0, content_block={"type": "text", "text": ""})
                + ev("content_block_delta", index=0, delta={"type": "text_delta", "text": "Let me "})
                + ev("content_block_delta", index=0, delta={"type": "text_delta", "text": "search."})
                + ev("content_block_stop", index=0)
                + ev("content_block_start", index=1, content_block={"type": "tool_use", "id": "toolu_01",
                                                                     "name": "catalogue__search", "input": {}})
                + ev("content_block_delta", index=1, delta={"type": "input_json_delta", "partial_json": "{\"query\": \"JAMB\"}"})
                + ev("content_block_stop", index=1)
                + ev("message_delta", delta={"stop_reason": "tool_use", "stop_sequence": None}, usage={"output_tokens": 40})
                + ev("message_stop"))
        return httpx2.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    p, seen = _anthropic(handler)
    sink = Sink()
    out = run(p.complete(_req(), sink))
    assert seen[0]["body"]["stream"] is True
    assert sink.deltas == ["Let me ", "search."]
    assert out.text == "Let me search." and out.tool_calls[0].name == "catalogue.search"
    assert out.tool_calls[0].arguments == {"query": "JAMB"} and out.usage.output_tokens == 40


@pytest.mark.parametrize("name", ["openai", "groq"])
def test_openai_compatible_streaming_assembles_text_and_tool_calls(name):
    chunks = [
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": "Searching "}}]},
        {"choices": [{"index": 0, "delta": {"content": "now."}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call_9", "type": "function",
                                                            "function": {"name": "catalogue__search", "arguments": "{\"que"}}]}}]},
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"arguments": "ry\": \"WAEC\"}"}}]}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]
    usage = {"prompt_tokens": 80, "completion_tokens": 12}
    chunks.append({"choices": [], "usage": usage} if name == "openai" else {"choices": [], "x_groq": {"usage": usage}})
    p, seen = _openai(name, lambda r: httpx.Response(200, content=_sse(*chunks, done=True),
                                                     headers={"content-type": "text/event-stream"}))
    sink = Sink()
    out = run(p.complete(_req(), sink))
    assert seen[0]["body"]["stream"] is True
    assert sink.deltas == ["Searching ", "now."] and out.text == "Searching now."
    assert out.tool_calls == [ToolCall("call_9", "catalogue.search", {"query": "WAEC"})]
    assert out.stop_reason == "tool_use" and (out.usage.input_tokens, out.usage.output_tokens) == (80, 12)


def test_gemini_streaming_merges_parts_and_skips_thoughts():
    parts = [
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "hidden", "thought": True}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "Here are "}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "two packs."}]}, "finishReason": "STOP"}],
         "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 9}},
    ]
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, content=_sse(*parts), headers={"content-type": "text/event-stream"})

    p = GeminiProvider(api_key="g", model="gemini-x", base_url="https://x", timeout=5,
                       client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    sink = Sink()
    out = run(p.complete(_req(), sink))
    assert ":streamGenerateContent" in seen[0] and "alt=sse" in seen[0]
    assert sink.deltas == ["Here are ", "two packs."] and out.text == "Here are two packs."
    assert out.stop_reason == "end_turn" and out.usage.output_tokens == 9
