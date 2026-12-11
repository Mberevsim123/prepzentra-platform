"""Shared HTTP plumbing for the REST adapters (OpenAI, Groq, Gemini): bounded retries with back-off on transient
failures, and a clean split between retryable and permanent errors. Response bodies are never logged (they may
echo prompts); only status codes travel in exceptions."""

from __future__ import annotations

import asyncio
import secrets
from typing import Any

import httpx

from app.integrations.ai.types import AIPermanentError, AITransientError

MAX_RESPONSE_BYTES = 2_000_000


async def post_json(client: httpx.AsyncClient, provider: str, url: str, *, json: dict[str, Any],
                    headers: dict[str, str], retries: int) -> dict[str, Any]:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = await client.post(url, json=json, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = AITransientError(f"{provider}: {type(exc).__name__}")
        else:
            if resp.status_code in (408, 409, 429) or resp.status_code >= 500:
                last = AITransientError(f"{provider}: HTTP {resp.status_code}")
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit() and attempt < retries:
                    await asyncio.sleep(min(float(retry_after), 8.0))
                    continue
            elif resp.status_code >= 400:
                raise AIPermanentError(f"{provider}: HTTP {resp.status_code}")
            else:
                if len(resp.content) > MAX_RESPONSE_BYTES:
                    raise AIPermanentError(f"{provider}: response too large")
                try:
                    return resp.json()
                except ValueError as exc:
                    raise AITransientError(f"{provider}: invalid JSON") from exc
        if attempt < retries:
            await asyncio.sleep(min(0.5 * 2 ** attempt, 4.0) + secrets.randbelow(250) / 1000)
    assert last is not None
    raise last


async def stream_sse(client: httpx.AsyncClient, provider: str, url: str, *, json: dict[str, Any],
                     headers: dict[str, str], retries: int) -> Any:
    """POST and yield each server-sent JSON event. Failures before the first event are retried like `post_json`;
    a failure mid-stream raises AITransientError (the gateway then falls back to another provider)."""
    import json as _json

    last: Exception | None = None
    for attempt in range(retries + 1):
        started = False
        try:
            async with client.stream("POST", url, json=json, headers=headers) as resp:
                if resp.status_code in (408, 409, 429) or resp.status_code >= 500:
                    last = AITransientError(f"{provider}: HTTP {resp.status_code}")
                elif resp.status_code >= 400:
                    raise AIPermanentError(f"{provider}: HTTP {resp.status_code}")
                else:
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue
                        try:
                            event = _json.loads(data)
                        except ValueError:
                            continue
                        started = True
                        yield event
                    return
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            if started:
                raise AITransientError(f"{provider}: stream interrupted") from exc
            last = AITransientError(f"{provider}: {type(exc).__name__}")
        if attempt < retries:
            await asyncio.sleep(min(0.5 * 2 ** attempt, 4.0) + secrets.randbelow(250) / 1000)
    assert last is not None
    raise last
