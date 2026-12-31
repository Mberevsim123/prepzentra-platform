"""Live progress of agent tasks (streaming answers). The worker publishes; the API relays to browsers as SSE.

Events go to a Redis stream per task (`agent:stream:<task id>`, capped and expiring), so a browser that connects late
or reconnects (Last-Event-ID) replays what it missed. Event types:
  status  {"text": "Checking your orders…"}      what the agent is doing now
  text    {"text": "<answer so far>"}            a cleaned, redacted SNAPSHOT of the answer being written
  reset   {}                                     discard the text (the agent moved on to use a tool, or a provider
                                                  fallback restarted the answer)
  done    {"status": "COMPLETED", "code": null}  the task finished; fetch the final answer
Snapshots (not raw deltas) are sent so that redaction and Markdown clean-up apply to every byte the user sees.
Publishing never breaks a task: if Redis is unavailable, the task simply finishes without live updates.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.security import DecryptionError, decrypt_field, encrypt_field
from app.core.text import professional_text
from app.modules.agents import guard

log = get_logger(__name__)

STREAM_TTL_SECONDS = 3600
_CONTEXT = "redis.agent_stream"  # answers may mention a customer's orders: only ciphertext reaches Redis
MAX_EVENTS = 400
FLUSH_INTERVAL = 0.06   # seconds between snapshots while text streams (smooth, without flooding)
FLUSH_CHARS = 48

FRIENDLY_STATUS = {
    "my.orders": "Checking your orders", "orders.lookup": "Looking up the order",
    "catalogue.search": "Searching study materials", "jobs.search": "Searching recruitment updates",
    "knowledge.search": "Checking our help articles", "memory.recall": "Recalling earlier conversations",
    "memory.remember": "Saving a note for next time", "support.create_ticket": "Opening a support ticket",
    "support.open_requests": "Reviewing open support requests", "web.search": "Searching official sources",
    "web.fetch": "Reading the source page", "research.record_finding": "Recording a verified finding",
    "research.list_findings": "Reviewing research findings", "research.submit_for_review": "Preparing a draft for review",
    "content.create_job_draft": "Drafting a recruitment update", "education.draft_study_guide": "Drafting a study guide",
    "ops.dashboard": "Reading operational indicators", "ops.health": "Checking system health",
    "ops.outbox_failures": "Checking background jobs", "finance.work_queue": "Checking the finance queue",
    "finance.reconciliation_cases": "Reviewing reconciliation cases", "finance.report": "Preparing the finance summary",
    "bi.catalogue_stats": "Analysing the catalogue", "bi.content_gaps": "Looking for content gaps",
    "security.audit_summary": "Reviewing security events", "security.agent_violations": "Reviewing agent security signals",
    "quality.page_audit": "Auditing the page", "quality.check_links": "Checking application links",
    "quality.incomplete_products": "Checking material listings", "notify.email_me": "Preparing your e-mail",
    "report.create_pdf": "Building the PDF report", "agents.delegate": "Asking a specialist agent",
    "schedules.create": "Proposing a schedule",
}


def key(task_id: uuid.UUID | str) -> str:
    return f"agent:stream:{task_id}"


async def publish(task_id: uuid.UUID | str, type_: str, **data: Any) -> None:
    try:
        r = get_redis()
        await r.xadd(key(task_id), {"e": encrypt_field(json.dumps({"type": type_, **data}), _CONTEXT)}, maxlen=MAX_EVENTS, approximate=True)
        await r.expire(key(task_id), STREAM_TTL_SECONDS)
    except Exception:  # noqa: BLE001 - live updates are best-effort; the task itself must not fail
        log.warning("agent_stream_publish_failed", task_id=str(task_id))


async def status(task_id: uuid.UUID | str, tool: str | None = None, text: str | None = None) -> None:
    await publish(task_id, "status", text=text or f"{FRIENDLY_STATUS.get(tool or '', 'Working on it')}…")


_OPEN_TAG = re.compile(r"<[^>]*$")
_LAST_TOKEN = re.compile(r"(\S+)$")
_LEFTOVER_MARKS = re.compile(r"\*\*|__|`")


def _hold_back_unfinished(raw: str) -> str:
    """While an answer is still arriving, hide a tail that cannot be cleaned yet: a half-written tag, e-mail
    address, link or formatting mark. It appears as soon as the rest of it arrives."""
    raw = _OPEN_TAG.sub("", raw)
    m = _LAST_TOKEN.search(raw)
    if m and re.search(r"[@<\[\]()*_`#|]", m.group(1)):
        raw = raw[: m.start()]
    return raw


class TaskStream:
    """Gateway stream sink for one model call: throttled, cleaned, redacted snapshots of the answer."""

    def __init__(self, task_id: uuid.UUID, keep_emails: frozenset[str] = frozenset()) -> None:
        self.task_id, self.keep = task_id, keep_emails
        self.parts: list[str] = []
        self.sent_len = 0
        self.last = 0.0

    def snapshot(self, final: bool = False) -> str:
        raw = "".join(self.parts)
        if not final:
            raw = _hold_back_unfinished(raw)
        text = professional_text(raw)
        if not final:
            text = _LEFTOVER_MARKS.sub("", text)  # an opening "**" whose closing half has not arrived yet
        return guard.redact(text, keep_emails=self.keep)[0]

    async def delta(self, text: str) -> None:
        self.parts.append(text)
        size = sum(len(p) for p in self.parts)
        if time.monotonic() - self.last >= FLUSH_INTERVAL or size - self.sent_len >= FLUSH_CHARS:
            await self.flush()

    async def flush(self, final: bool = False) -> None:
        size = sum(len(p) for p in self.parts)
        if size == self.sent_len and not (final and size):
            return
        self.sent_len, self.last = size, time.monotonic()
        await publish(self.task_id, "text", text=self.snapshot(final))

    async def reset(self) -> None:
        self.parts, self.sent_len = [], 0
        await publish(self.task_id, "reset")


async def read(task_id: uuid.UUID | str, last_id: str, block_ms: int) -> list[tuple[str, dict[str, Any]]]:
    """Events after `last_id` ("0" = from the start), waiting up to `block_ms` for new ones."""
    # BLOCK 0 means "wait forever" in Redis, so a zero wait is sent as no BLOCK at all (return immediately).
    rows = await get_redis().xread({key(task_id): last_id}, count=100, block=block_ms if block_ms > 0 else None)
    out: list[tuple[str, dict[str, Any]]] = []
    for _stream, entries in rows or []:
        for entry_id, fields in entries:
            raw = fields.get(b"e") or fields.get("e")
            try:
                out.append((entry_id.decode() if isinstance(entry_id, bytes) else entry_id,
                            json.loads(decrypt_field(raw.decode() if isinstance(raw, bytes) else raw, _CONTEXT))))
            except (AttributeError, TypeError, ValueError, DecryptionError):
                continue
    return out
