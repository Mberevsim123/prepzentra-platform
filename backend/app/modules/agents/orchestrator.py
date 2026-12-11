"""Agent orchestrator: runs one task through a bounded plan → act → observe loop (docs/agents.md §2.2).

Design rules:
- No database transaction is held open while waiting for a model: each turn reads a snapshot, calls the gateway,
  then writes the result in a new short transaction that re-checks the task's status first.
- Every turn re-checks the kill switch, the deadline, the step limit, the token/cost budgets, the daily cost ceiling
  and the initiator's account status. Every tool call goes through `policy.authorise`.
- Tool calls are idempotent per (task, call id): a call already recorded is never executed twice.
- Delegation runs the child task inline, bounded by depth and an ancestry cycle check, sharing the parent's budget.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.text import professional_text
from app.core.time import utcnow
from app.events.outbox import emit
from app.integrations.ai.gateway import get_gateway
from app.integrations.ai.types import AIError, CompletionRequest, Message
from app.modules.agents import guard, live, policy
from app.modules.agents.catalog import system_prompt
from app.modules.agents.models import (
    TERMINAL,
    TRANSITIONS,
    Agent,
    AgentApproval,
    AgentEvent,
    AgentMessage,
    AgentTask,
    AgentTaskStep,
    AgentToolCall,
    AgentUsageRecord,
    ApprovalStatus,
    Decision,
    TaskStatus,
)
from app.modules.agents.tools import DELEGATE, DelegateIn, ToolContext
from app.modules.audit import service as audit

log = get_logger(__name__)

LEASE = timedelta(minutes=10)
RETRY_DELAY_SECONDS = 30


class TaskStop(Exception):
    def __init__(self, status: str, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


# ================================================================================================ state helpers
def transition(task: AgentTask, new: str) -> None:
    if new not in TRANSITIONS.get(task.status, frozenset()):
        raise RuntimeError(f"Illegal agent task transition {task.status} -> {new}")
    task.status = new


async def enqueue(db: AsyncSession, task: AgentTask, *, delay_seconds: int = 0) -> None:
    """Move a task to QUEUED (in the caller's transaction); the agents scheduler picks it up when due."""
    if task.status != TaskStatus.QUEUED:
        transition(task, TaskStatus.QUEUED)
    task.run_count += 1
    task.lease_until = None
    task.not_before = utcnow() + timedelta(seconds=delay_seconds) if delay_seconds else None


def _neutral(conversation: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop provider-native content (e.g. thinking blocks) once a task ends: not needed for replay any more."""
    return [{**m, "native": None} for m in conversation]


async def finish(db: AsyncSession, task: AgentTask, status: str, *, code: str | None = None, message: str | None = None,
                 result: str | None = None) -> None:
    if task.status in TERMINAL:
        return
    if status == TaskStatus.COMPLETED and task.status != TaskStatus.VALIDATING:
        transition(task, TaskStatus.VALIDATING)
    transition(task, status)
    task.error_code, task.error_message = code, (message[:500] if message else None)
    task.result = result
    task.finished_at = utcnow()
    task.lease_until = None
    task.conversation = _neutral(task.conversation)
    await db.execute(update(AgentApproval).where(AgentApproval.task_id == task.id,
                                                 AgentApproval.status == ApprovalStatus.PENDING)
                     .values(status=ApprovalStatus.EXPIRED, decided_at=utcnow()))
    event = {TaskStatus.COMPLETED: "agent.task.completed", TaskStatus.CANCELLED: "agent.task.cancelled",
             TaskStatus.EXPIRED: "agent.task.expired"}.get(status, "agent.task.failed")
    await emit(db, event, {"task_id": task.id, "status": status, "code": code})
    audit.record(db, action=f"agents.task_{status.lower()}", actor_id=task.initiated_by, resource_type="agent_task",
                 resource_id=task.id, outcome="SUCCESS" if status == TaskStatus.COMPLETED else "FAILURE",
                 details={"code": code, "tokens": task.tokens_used, "cost_usd": str(task.cost_used_usd),
                          "steps": task.steps_used})
    from app.modules.agents import context

    await context.update_session_summary(db, task)
    try:
        await context.WorkingMemory(task.id).clear()
    except Exception:  # noqa: BLE001 - scratch state expires by TTL anyway
        log.debug("working_memory_clear_failed", task_id=str(task.id))
    await live.publish(task.id, "done", status=status, code=code)


async def _claim(task_id: uuid.UUID, from_status: str = TaskStatus.QUEUED) -> bool:
    """Atomically take ownership of a task (exactly one runner wins, however often it is scheduled)."""
    async with SessionLocal() as db:
        res = await db.execute(
            update(AgentTask).where(AgentTask.id == task_id, AgentTask.status == from_status)
            .values(status=case((AgentTask.plan.is_(None), TaskStatus.PLANNING), else_=TaskStatus.RUNNING),
                    lease_until=utcnow() + LEASE, attempts=AgentTask.attempts + 1,
                    started_at=func.coalesce(AgentTask.started_at, utcnow()))
            .returning(AgentTask.id))
        claimed = res.scalar_one_or_none() is not None
        await db.commit()
        return claimed


async def daily_cost_usd(db: AsyncSession, agent_id: uuid.UUID | None = None) -> Decimal:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    stmt = select(func.coalesce(func.sum(AgentUsageRecord.cost_usd), 0)).where(AgentUsageRecord.created_at >= start)
    if agent_id is not None:
        stmt = stmt.where(AgentUsageRecord.agent_id == agent_id)
    total = await db.scalar(stmt)
    return Decimal(str(total or 0))


async def _preflight(db: AsyncSession, task: AgentTask, agent: Agent) -> None:
    """Every limit and control, checked before each model call. Raises TaskStop."""
    ok, why = await policy.agents_enabled(db)
    if not ok:
        raise TaskStop(TaskStatus.CANCELLED, "AGENTS_DISABLED", why or "Agents are disabled.")
    if agent.status != "ACTIVE":
        raise TaskStop(TaskStatus.CANCELLED, "AGENT_INACTIVE", f"Agent {agent.slug} was deactivated.")
    if utcnow() >= task.deadline_at:
        raise TaskStop(TaskStatus.EXPIRED, "DEADLINE", "The task passed its deadline.")
    if task.steps_used >= task.max_steps:
        raise TaskStop(TaskStatus.FAILED, "STEP_LIMIT", f"Stopped after {task.max_steps} steps without finishing.")
    if task.tokens_used >= task.token_budget:
        raise TaskStop(TaskStatus.FAILED, "TOKEN_BUDGET", f"Token budget of {task.token_budget} reached.")
    if task.cost_used_usd >= task.cost_budget_usd:
        raise TaskStop(TaskStatus.FAILED, "COST_BUDGET", f"Cost budget of ${task.cost_budget_usd} reached.")
    if await daily_cost_usd(db) >= Decimal(str(settings.AGENT_DAILY_COST_LIMIT_USD)):
        raise TaskStop(TaskStatus.FAILED, "DAILY_COST_LIMIT", "The daily AI spending limit for agents was reached.")
    if agent.daily_budget_usd is not None and await daily_cost_usd(db, agent.id) >= agent.daily_budget_usd:
        raise TaskStop(TaskStatus.FAILED, "AGENT_DAILY_BUDGET", f"Agent {agent.slug} reached its daily budget.")
    if await policy.live_user_permissions(db, task.initiated_by) is None:
        raise TaskStop(TaskStatus.CANCELLED, "INITIATOR_INACTIVE", "The user who started this task is no longer active.")
    from app.modules.agents.context import conversation_tokens

    if conversation_tokens(task.conversation) > settings.AGENT_CONVERSATION_TOKEN_LIMIT:
        raise TaskStop(TaskStatus.FAILED, "CONTEXT_LIMIT", "The task's working context grew too large; start a "
                       "follow-up task in the same conversation to continue.")


# ================================================================================================ tool execution
async def _ancestry(db: AsyncSession, task: AgentTask) -> list[str]:
    slugs, cur = [], task
    while cur is not None:
        agent = await db.get(Agent, cur.agent_id)
        slugs.append(agent.slug if agent else "?")
        cur = await db.get(AgentTask, cur.parent_id) if cur.parent_id else None
    return slugs


async def _delegate(db: AsyncSession, task: AgentTask, agent: Agent, args: DelegateIn) -> tuple[str, bool]:
    from app.modules.agents import service

    if task.depth + 1 > settings.AGENT_MAX_DELEGATION_DEPTH:
        return f"Delegation refused: maximum delegation depth ({settings.AGENT_MAX_DELEGATION_DEPTH}) reached.", True
    target = await db.scalar(select(Agent).where(Agent.slug == args.agent))
    if target is None or target.status != "ACTIVE":
        return f"Delegation refused: agent '{args.agent}' does not exist or is inactive.", True
    if target.slug in await _ancestry(db, task):
        return f"Delegation refused: '{target.slug}' is already working on this objective (cycle).", True
    remaining_tokens = task.token_budget - task.tokens_used
    remaining_cost = task.cost_budget_usd - task.cost_used_usd
    if remaining_tokens <= 0 or remaining_cost <= 0:
        return "Delegation refused: no budget left for a sub-task.", True
    child = await service.new_task(db, agent=target, initiated_by=task.initiated_by, objective=args.objective,
                                   parent=task, token_budget=remaining_tokens, cost_budget=remaining_cost,
                                   source="delegation")
    db.add(AgentMessage(kind="DELEGATION_REQUEST", schema_version=1, from_task_id=task.id, to_task_id=child.id,
                        from_agent_id=agent.id, to_agent_id=target.id,
                        payload={"objective": args.objective, "budget_tokens": remaining_tokens,
                                 "budget_usd": str(remaining_cost), "depth": child.depth}))
    await db.commit()
    await run_task(child.id, from_status=TaskStatus.CREATED)  # inline; the scheduler never picks CREATED tasks
    child = await db.get(AgentTask, child.id, populate_existing=True)
    task.tokens_used += child.tokens_used
    task.cost_used_usd += child.cost_used_usd
    db.add(AgentMessage(kind="DELEGATION_RESULT", schema_version=1, from_task_id=child.id, to_task_id=task.id,
                        from_agent_id=target.id, to_agent_id=agent.id,
                        payload={"status": child.status, "result": (child.result or "")[:4000],
                                 "error_code": child.error_code, "tokens": child.tokens_used}))
    if child.status == TaskStatus.COMPLETED:
        return f"Result from {target.slug} (task {child.id}):\n{child.result}", False
    if child.status == TaskStatus.AWAITING_APPROVAL:
        return (f"Sub-task {child.id} for {target.slug} is waiting for human approval; its result is not available "
                "in this run."), False
    return f"Sub-task for {target.slug} ended {child.status}: {child.error_message or 'no result'}", True


async def _execute(db: AsyncSession, task: AgentTask, agent: Agent, verdict: policy.Verdict) -> tuple[str, bool]:
    """Run an authorised tool. Returns (output for the model, is_error)."""
    tool = verdict.tool
    assert tool is not None
    if tool.name == DELEGATE:
        return await _delegate(db, task, agent, verdict.args)
    user_perms = await policy.live_user_permissions(db, task.initiated_by) or frozenset()
    ctx = ToolContext(db=db, principal=policy.effective_principal(task.initiated_by, user_perms, agent),  # type: ignore[arg-type]
                      task_id=task.id, agent_slug=agent.slug, depth=task.depth, user_permissions=user_perms)
    try:
        payload = await asyncio.wait_for(tool.handler(ctx, verdict.args), timeout=tool.timeout_seconds)
    except TimeoutError:
        return f"Tool {tool.name} timed out after {tool.timeout_seconds:.0f}s.", True
    except AppError as exc:  # a business rule refused the action: its message is safe to show
        return f"Tool {tool.name} was refused by the application: {exc.message}", True
    except Exception:  # noqa: BLE001 - never leak internals to the model
        log.error("agent_tool_failed", exc_info=True, tool=tool.name, task_id=str(task.id))
        return f"Tool {tool.name} failed unexpectedly.", True
    try:
        payload = tool.validate_output(payload)
    except ValidationError:
        log.error("agent_tool_contract_violation", tool=tool.name, task_id=str(task.id))
        return f"Tool {tool.name} returned data in an unexpected format; it was discarded.", True
    return guard.wrap_tool_output(tool.name, payload), False


async def _handle_call(db: AsyncSession, task: AgentTask, agent: Agent, step: AgentTaskStep | None, call_id: str,
                       name: str, arguments: dict[str, Any], *, approved: bool = False,
                       existing: AgentToolCall | None = None) -> tuple[str | None, bool]:
    """Authorise, execute and record one call. Returns (tool message text or None if awaiting approval, is_error)."""
    verdict = await policy.authorise(db, agent=agent, task=task, name=name, arguments=arguments, approved=approved)
    rec = existing or AgentToolCall(task_id=task.id, step_id=step.id if step else None, call_id=call_id[:128],
                                    tool=name[:80], arguments=guard.sanitize_arguments(arguments))
    rec.risk = verdict.tool.risk if verdict.tool else None
    rec.decision, rec.reason = verdict.decision, verdict.reason[:300]
    if existing is None:
        db.add(rec)
        await db.flush()
    if verdict.decision == Decision.APPROVAL_REQUIRED:
        db.add(AgentApproval(task_id=task.id, tool_call_id=rec.id, tool=name, risk=verdict.tool.risk,  # type: ignore[union-attr]
                             arguments=rec.arguments))
        audit.record(db, action="agents.approval_requested", actor_id=task.initiated_by, resource_type="agent_task",
                     resource_id=task.id, details={"tool": name, "agent": agent.slug})
        await emit(db, "agent.approval.required", {"task_id": task.id, "tool": name})
        return None, False
    if not verdict.allowed:
        audit.record(db, action="agents.tool_denied", outcome="FAILURE", actor_id=task.initiated_by,
                     resource_type="agent_task", resource_id=task.id,
                     details={"tool": name, "agent": agent.slug, "reason": verdict.reason[:200]})
        return f"Not permitted: {verdict.reason}", True
    started = time.perf_counter()
    output, is_error = await _execute(db, task, agent, verdict)
    rec.duration_ms = int((time.perf_counter() - started) * 1000)
    hits = guard.detect_injection(output) if not is_error else []
    if hits:
        rec.flagged = task.flagged = True
        audit.record(db, action="agents.injection_suspected", outcome="FAILURE", actor_id=task.initiated_by,
                     resource_type="agent_task", resource_id=task.id, details={"tool": name, "patterns": hits})
        await emit(db, "agent.security.violation", {"task_id": task.id, "tool": name, "patterns": hits})
        await raise_event(db, "security.injection_suspected", "WARNING", f"Possible prompt injection in {name} output.",
                          agent_id=agent.id, task_id=task.id, details={"patterns": hits})
    stored, _ = guard.redact(output)
    rec.output = stored[:20_000]
    if is_error:
        rec.decision = Decision.FAILED
    elif verdict.tool and verdict.tool.audit:
        audit.record(db, action="agents.tool_executed", actor_id=task.initiated_by, resource_type="agent_task",
                     resource_id=task.id, details={"tool": name, "agent": agent.slug, "risk": verdict.tool.risk})
    return stored, is_error


async def _apply_decided_approvals(db: AsyncSession, task: AgentTask, agent: Agent) -> None:
    """Feed human decisions back into the conversation, re-authorising approved calls just before running them."""
    rows = (await db.scalars(select(AgentApproval).where(
        AgentApproval.task_id == task.id, AgentApproval.applied.is_(False),
        AgentApproval.status.in_((ApprovalStatus.APPROVED, ApprovalStatus.REJECTED))))).all()
    for appr in rows:
        rec = await db.get(AgentToolCall, appr.tool_call_id)
        call_msg = next((tc for m in reversed(task.conversation) for tc in m.get("tool_calls") or []
                         if tc["id"] == rec.call_id), None)
        if appr.status == ApprovalStatus.APPROVED and call_msg is not None:
            text, is_error = await _handle_call(db, task, agent, None, rec.call_id, rec.tool, call_msg["arguments"],
                                                approved=True, existing=rec)
            text = text or "Approval could not be applied."
        else:
            text, is_error = f"A human reviewer rejected this action.{(' Note: ' + appr.note) if appr.note else ''}", True
            rec.decision, rec.reason = Decision.DENIED, "Rejected by reviewer."
        task.conversation = [*task.conversation, Message(role="tool", tool_call_id=rec.call_id, text=text,
                                                          is_error=is_error).to_json()]
        appr.applied = True


# ================================================================================================ planning
async def _plan(db: AsyncSession, task: AgentTask, agent: Agent) -> None:
    """PLANNING: decide the tool set and permissions this task can use, pack its context, record the plan."""
    from app.modules.agents import context

    user_perms = await policy.live_user_permissions(db, task.initiated_by) or frozenset()
    eff = policy.effective_principal(task.initiated_by, user_perms, agent)  # type: ignore[arg-type]
    tools = policy.visible_tools(agent, task, eff)
    task.required_permissions = sorted({p for t in tools for p in t.required_permissions})
    ctx_text = await context.build_context(db, task=task, agent=agent, perms=eff.permissions,
                                           is_staff="admin.access" in user_perms)
    if ctx_text and task.conversation:
        first = dict(task.conversation[0])
        first["text"] = first["text"] + ctx_text
        task.conversation = [first, *task.conversation[1:]]
    task.plan = {"tools": [t.name for t in tools], "approval_needed_for": [t.name for t in tools if policy.needs_approval(t)],
                 "max_steps": task.max_steps, "token_budget": task.token_budget,
                 "cost_budget_usd": str(task.cost_budget_usd), "context_items": len((await _ctx_items(db, task)) or []),
                 "approach": None}
    transition(task, TaskStatus.RUNNING)


async def _ctx_items(db: AsyncSession, task: AgentTask) -> list[Any]:
    from app.modules.agents.models import AgentContext

    c = await db.get(AgentContext, task.context_id) if task.context_id else None
    return c.items if c else []


async def raise_event(db: AsyncSession, type_: str, severity: str, message: str, *, agent_id: uuid.UUID | None = None,
                      task_id: uuid.UUID | None = None, details: dict[str, Any] | None = None,
                      dedupe_key: str | None = None) -> None:
    """Record an agent event/alert. CRITICAL alerts also notify everyone holding agents.manage (via the outbox)."""
    from sqlalchemy.dialects.postgresql import insert

    stmt = insert(AgentEvent).values(id=uuid.uuid4(), type=type_, severity=severity, message=message[:500],
                                     agent_id=agent_id, task_id=task_id, details=details or {}, dedupe_key=dedupe_key,
                                     created_at=utcnow())
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(index_elements=["dedupe_key"])
    res = await db.execute(stmt.returning(AgentEvent.id))
    if severity == "CRITICAL" and res.scalar_one_or_none() is not None:
        from sqlalchemy import text as sql

        managers = [r[0] for r in await db.execute(sql(
            "SELECT DISTINCT ur.user_id FROM user_roles ur JOIN role_permissions rp ON rp.role_id = ur.role_id "
            "JOIN permissions p ON p.id = rp.permission_id JOIN users u ON u.id = ur.user_id "
            "WHERE p.code = 'agents.manage' AND u.status = 'ACTIVE' LIMIT 20"))]
        await emit(db, "system.health.degraded", {"type": type_, "message": message, "notify_user_ids": managers})


# ================================================================================================ main loop
async def run_task(task_id: uuid.UUID, *, from_status: str = TaskStatus.QUEUED) -> None:
    if not await _claim(task_id, from_status):
        return  # not QUEUED (already running elsewhere, cancelled or finished): at-least-once delivery is safe
    try:
        await _loop(task_id)
    except Exception:  # noqa: BLE001 - a crashed task must end in a clean, visible state
        log.error("agent_task_crashed", exc_info=True, task_id=str(task_id))
        async with SessionLocal() as db:
            task = await db.get(AgentTask, task_id, with_for_update=True)
            if task and task.status not in TERMINAL:
                await finish(db, task, TaskStatus.FAILED, code="INTERNAL_ERROR", message="The task failed unexpectedly.")
                await db.commit()


async def _loop(task_id: uuid.UUID) -> None:
    gateway = get_gateway()
    while True:
        # ---------------------------------------------------------------- snapshot + checks (short transaction)
        async with SessionLocal() as db:
            task = await db.get(AgentTask, task_id, with_for_update=True)
            if task is None or task.status not in (TaskStatus.RUNNING, TaskStatus.PLANNING):
                return  # cancelled (or otherwise moved) while we were away
            agent = await db.get(Agent, task.agent_id)
            if task.status == TaskStatus.PLANNING:
                await _plan(db, task, agent)
            try:
                await _preflight(db, task, agent)
            except TaskStop as stop:
                await finish(db, task, stop.status, code=stop.code, message=stop.message)
                await db.commit()
                return
            await _apply_decided_approvals(db, task, agent)
            user_perms = await policy.live_user_permissions(db, task.initiated_by) or frozenset()
            eff = policy.effective_principal(task.initiated_by, user_perms, agent)  # type: ignore[arg-type]
            tools = policy.visible_tools(agent, task, eff)
            request = CompletionRequest(
                system=system_prompt(agent.system_prompt),
                messages=[Message.from_json(m) for m in task.conversation],
                tools=[t.spec() for t in tools],
                max_tokens=max(256, min(settings.AGENT_MAX_OUTPUT_TOKENS, task.token_budget - task.tokens_used)),
                effort="medium",
            )
            prefer = task.provider or agent.provider_preference
            task.lease_until = utcnow() + LEASE
            from app.modules.identity.models import User

            initiator = await db.get(User, task.initiated_by) if task.initiated_by else None
            keep = frozenset({initiator.email.lower()}) if initiator else frozenset()
            first_step = task.steps_used == 0
            await db.commit()
        if first_step:
            await live.status(task_id, text="Thinking…")
        stream = live.TaskStream(task_id, keep)

        # ---------------------------------------------------------------- model call (no transaction held)
        try:
            completion = await gateway.complete(request, prefer=prefer, sink=stream)
            await stream.flush(final=True)
        except AIError as exc:
            async with SessionLocal() as db:
                task = await db.get(AgentTask, task_id, with_for_update=True)
                if task is None or task.status != TaskStatus.RUNNING:
                    return
                if task.attempts <= task.max_retries:
                    await enqueue(db, task, delay_seconds=RETRY_DELAY_SECONDS)  # controlled retry later
                    audit.record(db, action="agents.task_retry_scheduled", actor_id=task.initiated_by,
                                 resource_type="agent_task", resource_id=task.id, details={"error": str(exc)[:200]})
                else:
                    await finish(db, task, TaskStatus.FAILED, code="PROVIDER_UNAVAILABLE",
                                 message="No AI provider could complete the request.")
                await db.commit()
            return

        # ---------------------------------------------------------------- record + act (short transaction)
        async with SessionLocal() as db:
            task = await db.get(AgentTask, task_id, with_for_update=True)
            agent = await db.get(Agent, task.agent_id)
            summary, _ = guard.redact(professional_text(completion.text))
            step = AgentTaskStep(task_id=task.id, seq=task.steps_used + 1, provider=completion.provider,
                                 model=completion.model[:80], stop_reason=completion.stop_reason,
                                 summary=(summary[:4000] or None), input_tokens=completion.usage.input_tokens,
                                 output_tokens=completion.usage.output_tokens,
                                 cost_usd=Decimal(str(completion.cost_usd)))
            db.add(step)
            db.add(AgentUsageRecord(task_id=task.id, agent_id=agent.id, provider=completion.provider,
                                    model=completion.model[:80], input_tokens=completion.usage.input_tokens,
                                    output_tokens=completion.usage.output_tokens,
                                    cost_usd=Decimal(str(completion.cost_usd))))
            task.steps_used += 1
            task.tokens_used += completion.usage.total
            task.cost_used_usd += Decimal(str(completion.cost_usd))
            task.provider = task.provider or completion.provider
            # The "approach" is what the agent said while starting to act (text alongside tool calls), never the
            # final answer — otherwise the Plan panel would just repeat the result.
            if task.plan is not None and not task.plan.get("approach") and completion.text and completion.tool_calls:
                task.plan = {**task.plan, "approach": guard.redact(professional_text(completion.text))[0][:1500]}
            await db.flush()
            if task.status != TaskStatus.RUNNING:  # cancelled during the call: keep the usage, stop here
                await db.commit()
                return
            task.conversation = [*task.conversation, completion.as_message().to_json()]

            if completion.stop_reason == "refusal":
                await finish(db, task, TaskStatus.FAILED, code="MODEL_REFUSED",
                             message="The AI model declined this request.")
                await db.commit()
                return

            if not completion.tool_calls:
                await _complete(db, task, completion.text)
                await db.commit()
                return

            pending = False
            new_msgs: list[dict[str, Any]] = []
            if stream.parts:  # text written before deciding to use tools is preamble, not the answer
                await stream.reset()
            for i, call in enumerate(completion.tool_calls):
                if i < settings.AGENT_MAX_TOOL_CALLS_PER_STEP:
                    await live.status(task.id, tool=call.name)
                existing = await db.scalar(select(AgentToolCall).where(AgentToolCall.task_id == task.id,
                                                                       AgentToolCall.call_id == call.id[:128]))
                if existing is not None and existing.output is not None:  # idempotent replay after a crash
                    text, is_error = existing.output, existing.decision != Decision.ALLOWED
                elif i >= settings.AGENT_MAX_TOOL_CALLS_PER_STEP:
                    text, is_error = (f"Skipped: at most {settings.AGENT_MAX_TOOL_CALLS_PER_STEP} tool calls per step."), True
                else:
                    text, is_error = await _handle_call(db, task, agent, step, call.id, call.name, call.arguments)
                if text is None:
                    pending = True
                    continue
                new_msgs.append(Message(role="tool", tool_call_id=call.id, text=text, is_error=is_error).to_json())
            task.conversation = [*task.conversation, *new_msgs]
            if pending:
                transition(task, TaskStatus.AWAITING_APPROVAL)
                task.lease_until = None
            await db.commit()
            if pending:
                return


async def _complete(db: AsyncSession, task: AgentTask, text: str) -> None:
    transition(task, TaskStatus.VALIDATING)
    from app.modules.identity.models import User

    initiator = await db.get(User, task.initiated_by) if task.initiated_by else None
    keep = frozenset({initiator.email.lower()}) if initiator else frozenset()
    clean, redactions = guard.redact(professional_text(text), keep_emails=keep)
    if not clean:
        await finish(db, task, TaskStatus.FAILED, code="EMPTY_RESULT", message="The agent produced no answer.")
        return
    if redactions:
        audit.record(db, action="agents.output_redacted", actor_id=task.initiated_by, resource_type="agent_task",
                     resource_id=task.id, details={"redactions": redactions})
    await finish(db, task, TaskStatus.COMPLETED, result=clean[:20_000])


# ================================================================================================ scheduling
async def run_due(limit: int | None = None) -> int:
    """Scheduler job: run due QUEUED tasks, a few at a time (each claims itself atomically)."""
    async with SessionLocal() as db:
        ok, _ = await policy.agents_enabled(db)
        if not ok:
            return 0
        now = utcnow()
        ids = list((await db.scalars(
            select(AgentTask.id).where(AgentTask.status == TaskStatus.QUEUED,
                                       (AgentTask.not_before.is_(None)) | (AgentTask.not_before <= now))
            .order_by(AgentTask.priority, AgentTask.created_at).limit(limit or settings.AGENT_CONCURRENCY))).all())
    if ids:
        await asyncio.gather(*(run_task(i) for i in ids))
    return len(ids)


async def maintain() -> dict[str, int]:
    """Scheduler job: recover tasks whose runner died (lease passed) and expire stale approvals/tasks."""
    now = utcnow()
    recovered = expired = 0
    async with SessionLocal() as db:
        stale = (await db.scalars(select(AgentTask).where(AgentTask.status.in_((TaskStatus.RUNNING, TaskStatus.PLANNING)),
                                                          AgentTask.lease_until < now).with_for_update(skip_locked=True))).all()
        for task in stale:
            if task.attempts <= task.max_retries:
                await enqueue(db, task)
                recovered += 1
            else:
                await finish(db, task, TaskStatus.FAILED, code="WORKER_LOST", message="The task's worker stopped responding.")
        waiting = (await db.scalars(select(AgentTask).where(
            AgentTask.status.in_((TaskStatus.AWAITING_APPROVAL, TaskStatus.QUEUED)), AgentTask.deadline_at < now)
            .with_for_update(skip_locked=True))).all()
        for task in waiting:
            await finish(db, task, TaskStatus.EXPIRED, code="DEADLINE", message="The task passed its deadline.")
            expired += 1
        alerts = await _alerts(db)
        await db.commit()
    out = {"recovered": recovered, "expired": expired, "alerts": alerts}
    return {k: v for k, v in out.items() if v}


async def _alerts(db: AsyncSession) -> int:
    """Failure spikes per agent (last hour) and daily-budget warnings; deduplicated per hour/day."""
    now = utcnow()
    hour = now.strftime("%Y%m%d%H")
    raised = 0
    rows = (await db.execute(select(AgentTask.agent_id, func.count(),
                                    func.count().filter(AgentTask.status == TaskStatus.FAILED))
                             .where(AgentTask.finished_at >= now - timedelta(hours=1)).group_by(AgentTask.agent_id))).all()
    for agent_id, total, failed in rows:
        if total >= settings.AGENT_ALERT_MIN_TASKS and failed / total >= settings.AGENT_ALERT_FAILURE_RATE:
            agent = await db.get(Agent, agent_id)
            await raise_event(db, "agent.failure_spike", "CRITICAL",
                              f"{agent.name if agent else 'An agent'}: {failed} of {total} tasks failed in the last hour.",
                              agent_id=agent_id, details={"failed": failed, "total": total},
                              dedupe_key=f"failure_spike:{agent_id}:{hour}")
            raised += 1
    spent = await daily_cost_usd(db)
    limit = Decimal(str(settings.AGENT_DAILY_COST_LIMIT_USD))
    if limit > 0 and spent >= limit * Decimal("0.8"):
        await raise_event(db, "budget.daily_80_percent", "WARNING",
                          f"Agents have used ${spent:.2f} of the ${limit:.2f} daily limit.",
                          dedupe_key=f"budget80:{now:%Y%m%d}")
        raised += 1
    return raised


async def run_schedules() -> int:
    """Scheduler job: start tasks for due INTERVAL schedules (as the schedule's creator, with live permissions)."""
    from app.modules.agents import service
    from app.modules.agents.models import AgentSchedule

    started = 0
    async with SessionLocal() as db:
        ok, _ = await policy.agents_enabled(db)
        if not ok:
            return 0
        due = (await db.scalars(select(AgentSchedule).where(
            AgentSchedule.enabled.is_(True), AgentSchedule.kind == "INTERVAL", AgentSchedule.next_run_at <= utcnow())
            .with_for_update(skip_locked=True).limit(20))).all()
        for sch in due:
            sch.next_run_at = utcnow() + timedelta(minutes=sch.interval_minutes or 60)
            sch.last_run_at = utcnow()
            task = await service.start_scheduled_task(db, sch, trigger=None)
            if task is not None:
                started += 1
        await db.commit()
    return started


async def purge() -> dict[str, int]:
    """Retention: drop bulky data of long-finished tasks and expired context (usage and audit are kept)."""
    from sqlalchemy import delete

    from app.modules.agents.models import AgentContext, AgentMemory, AgentSession, KnowledgeDocument

    cutoff = utcnow() - timedelta(days=settings.AGENT_RETENTION_DAYS)
    now = utcnow()
    async with SessionLocal() as db:
        old = select(AgentTask.id).where(AgentTask.finished_at < cutoff)
        n_tasks = (await db.execute(update(AgentTask).where(AgentTask.id.in_(old), AgentTask.conversation != [])
                                    .values(conversation=[]))).rowcount or 0
        await db.execute(update(AgentToolCall).where(AgentToolCall.task_id.in_(old)).values(output=None))
        await db.execute(update(AgentTaskStep).where(AgentTaskStep.task_id.in_(old)).values(summary=None))
        mem = (await db.execute(delete(AgentMemory).where(AgentMemory.expires_at < now))).rowcount or 0
        ctx = (await db.execute(delete(AgentContext).where(AgentContext.expires_at < now))).rowcount or 0
        ses = (await db.execute(delete(AgentSession).where(AgentSession.expires_at < now))).rowcount or 0
        docs = (await db.execute(delete(KnowledgeDocument).where(KnowledgeDocument.expires_at < now))).rowcount or 0
        await db.commit()
    out = {"tasks": n_tasks, "memories": mem, "contexts": ctx, "sessions": ses, "documents": docs}
    return {k: v for k, v in out.items() if v}
