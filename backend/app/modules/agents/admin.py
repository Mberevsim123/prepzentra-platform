"""Administration services for the agent platform (docs/agents.md §15): agent registration and configuration,
capabilities, service permissions, memory, knowledge base, research sources/findings/reviews, schedules, alerts,
metrics and reports. Every mutation is audited; permission grants to agents are reserved for the super admin."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.pagination import paginate
from app.core.text import plain_text
from app.core.time import utcnow
from app.modules.agents import context, guard
from app.modules.agents.models import (
    Agent,
    AgentApproval,
    AgentCapability,
    AgentEvent,
    AgentMemory,
    AgentPermission,
    AgentSchedule,
    AgentSession,
    AgentStatus,
    AgentTask,
    AgentToolCall,
    KnowledgeChunk,
    KnowledgeDocument,
    MemoryScope,
    PublishingReview,
    ResearchFinding,
    ResearchSource,
    TaskStatus,
)
from app.modules.agents.tools import registry
from app.modules.audit import service as audit
from app.modules.identity.permissions import PERMISSIONS, SUPER_ADMIN


def _audit(db: AsyncSession, principal: Any, action: str, rtype: str, rid: Any, **details: Any) -> None:
    audit.record(db, action=f"agents.{action}", actor_id=principal.user.id, resource_type=rtype, resource_id=rid,
                 details=details or None)


# ================================================================================================ agents
async def _agent(db: AsyncSession, slug: str, *, lock: bool = False) -> Agent:
    stmt = select(Agent).where(Agent.slug == slug)
    agent = await db.scalar(stmt.with_for_update() if lock else stmt)
    if agent is None:
        raise NotFound("Agent not found.")
    return agent


def _check_tools(slug: str, tools: list[str]) -> None:
    bad = []
    for name in tools:
        t = registry.get(name)
        if t is None or (t.allowed_agents is not None and slug not in t.allowed_agents):
            bad.append(name)
    if bad:
        raise ValidationFailed(f"Not available to this agent: {', '.join(sorted(bad))}.", code="TOOL_NOT_ALLOWED")


async def create_agent(db: AsyncSession, principal: Any, data: dict[str, Any]) -> Agent:
    """Register a custom agent. It starts INACTIVE with no permissions; tools limited to general-purpose ones."""
    if await db.scalar(select(Agent.id).where(Agent.slug == data["slug"])):
        raise Conflict("An agent with that slug already exists.", code="SLUG_TAKEN")
    _check_tools(data["slug"], data.get("tools") or [])
    agent = Agent(slug=data["slug"], name=plain_text(data["name"]), description=plain_text(data["description"]),
                  system_prompt=data["system_prompt"].strip(), status=AgentStatus.INACTIVE, is_builtin=False,
                  provider_preference=data.get("provider_preference"), max_steps=data.get("max_steps"),
                  daily_budget_usd=data.get("daily_budget_usd"))
    agent.capability_rows = [AgentCapability(tool=t) for t in sorted(set(data.get("tools") or []))]
    agent.permission_rows = []  # no service permissions until the super admin grants them
    db.add(agent)
    await db.flush()
    _audit(db, principal, "agent_registered", "agent", agent.id, slug=agent.slug)
    await db.commit()
    return agent


async def delete_agent(db: AsyncSession, principal: Any, slug: str) -> None:
    """Custom agents only, and only before they have run: task history is part of the audit trail."""
    agent = await _agent(db, slug, lock=True)
    if agent.is_builtin:
        raise Forbidden("Built-in agents can't be deleted. Deactivate it instead.", code="BUILTIN_AGENT")
    tasks = int(await db.scalar(select(func.count()).select_from(AgentTask).where(AgentTask.agent_id == agent.id)) or 0)
    if tasks:
        raise Conflict(f"This agent has run {tasks} task{'s' if tasks != 1 else ''}, which are kept for the audit trail. "
                       "Deactivate it instead.", code="IN_USE", details={"in_use_by": {"tasks": tasks}})
    _audit(db, principal, "agent_deleted", "agent", agent.id, slug=agent.slug, name=agent.name)
    await db.delete(agent)
    await db.commit()


async def update_agent(db: AsyncSession, principal: Any, slug: str, data: dict[str, Any]) -> Agent:
    agent = await _agent(db, slug, lock=True)
    if "system_prompt" in data and agent.is_builtin and SUPER_ADMIN not in principal.roles:
        raise Forbidden("Only the super admin can change a built-in agent's instructions.", code="BUILTIN_PROMPT")
    for field in ("name", "description", "system_prompt", "provider_preference", "max_steps", "daily_budget_usd"):
        if field in data:
            value = data[field]
            setattr(agent, field, plain_text(value) if field in ("name", "description") and value else value)
    _audit(db, principal, "agent_configured", "agent", agent.id, fields=sorted(data))
    await db.commit()
    return agent


async def set_capabilities(db: AsyncSession, principal: Any, slug: str, tools: list[str]) -> Agent:
    agent = await _agent(db, slug, lock=True)
    _check_tools(slug, tools)
    agent.capability_rows = [AgentCapability(tool=t) for t in sorted(set(tools))]
    _audit(db, principal, "agent_capabilities_changed", "agent", agent.id, tools=sorted(set(tools)))
    await db.commit()
    await db.refresh(agent)
    return agent


async def set_permissions(db: AsyncSession, principal: Any, slug: str, permissions: list[str]) -> Agent:
    """Changing what an agent may ever do is reserved for the super admin (no self-assignment by agents or admins)."""
    if SUPER_ADMIN not in principal.roles:
        raise Forbidden("Only the super admin can change an agent's service permissions.", code="SUPER_ADMIN_REQUIRED")
    unknown = sorted(set(permissions) - set(PERMISSIONS))
    if unknown:
        raise ValidationFailed(f"Unknown permissions: {', '.join(unknown)}.", code="UNKNOWN_PERMISSION")
    agent = await _agent(db, slug, lock=True)
    agent.permission_rows = [AgentPermission(permission_code=p, granted_by=principal.user.id) for p in sorted(set(permissions))]
    _audit(db, principal, "agent_permissions_changed", "agent", agent.id, permissions=sorted(set(permissions)))
    await db.commit()
    await db.refresh(agent)
    return agent


# ================================================================================================ memory & knowledge
async def list_memories(db: AsyncSession, principal: Any, params: Any, scope: str | None) -> dict[str, Any]:
    stmt = select(AgentMemory).where(AgentMemory.expires_at > utcnow())
    if not principal.has("agents.read"):
        stmt = stmt.where(AgentMemory.scope == MemoryScope.USER, AgentMemory.owner_user_id == principal.user.id)
    if scope:
        stmt = stmt.where(AgentMemory.scope == scope)
    return await paginate(db, stmt.order_by(AgentMemory.created_at.desc()), params)


async def add_org_memory(db: AsyncSession, principal: Any, content: str, sensitivity: str) -> AgentMemory:
    m = await context.remember(db, scope=MemoryScope.ORG, content=content, provenance=f"staff:{principal.user.id}",
                               trust="HUMAN", sensitivity=sensitivity, created_by=principal.user.id)
    _audit(db, principal, "memory_added", "agent_memory", m.id, scope="ORG")
    await db.commit()
    return m


async def delete_memory(db: AsyncSession, principal: Any, memory_id: uuid.UUID) -> None:
    m = await db.get(AgentMemory, memory_id)
    if m is None or (m.owner_user_id != principal.user.id and not principal.has("agents.manage")):
        raise NotFound("Memory not found.")
    await db.delete(m)
    _audit(db, principal, "memory_deleted", "agent_memory", memory_id)
    await db.commit()


async def list_documents(db: AsyncSession, params: Any) -> dict[str, Any]:
    return await paginate(db, select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()), params)


async def add_document(db: AsyncSession, principal: Any, data: dict[str, Any]) -> KnowledgeDocument:
    if data["visibility"] == "RESTRICTED" and data.get("required_permission") not in PERMISSIONS:
        raise ValidationFailed("Restricted documents need a valid required permission.", code="PERMISSION_REQUIRED")
    doc = await context.add_document(db, title=data["title"], content=data["content"], visibility=data["visibility"],
                                     required_permission=data.get("required_permission"),
                                     sensitivity=data.get("sensitivity", "INTERNAL"), source_url=data.get("source_url"),
                                     provenance=f"staff:{principal.user.id}", created_by=principal.user.id)
    if data.get("expires_in_days"):
        doc.expires_at = utcnow() + timedelta(days=int(data["expires_in_days"]))
    _audit(db, principal, "knowledge_added", "knowledge_document", doc.id, visibility=doc.visibility)
    await db.commit()
    return doc


async def document_chunk_count(db: AsyncSession, doc_id: uuid.UUID) -> int:
    return int(await db.scalar(select(func.count()).select_from(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)) or 0)


async def delete_document(db: AsyncSession, principal: Any, doc_id: uuid.UUID) -> None:
    doc = await db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise NotFound("Document not found.")
    await db.delete(doc)
    _audit(db, principal, "knowledge_deleted", "knowledge_document", doc_id)
    await db.commit()


async def list_sessions(db: AsyncSession, principal: Any, params: Any) -> dict[str, Any]:
    stmt = select(AgentSession).where(AgentSession.user_id == principal.user.id, AgentSession.expires_at > utcnow())
    return await paginate(db, stmt.order_by(AgentSession.updated_at.desc()), params)


# ================================================================================================ research
async def list_sources(db: AsyncSession) -> list[ResearchSource]:
    return list((await db.scalars(select(ResearchSource).order_by(ResearchSource.category, ResearchSource.name))).all())


async def add_source(db: AsyncSession, principal: Any, data: dict[str, Any]) -> ResearchSource:
    from app.modules.agents.research import credibility

    if await db.scalar(select(ResearchSource.id).where(ResearchSource.url == data["url"])):
        raise Conflict("That source is already monitored.", code="SOURCE_EXISTS")
    score = credibility(data["url"])
    level = data.get("credibility") or ("HIGH" if score >= 85 else "MEDIUM" if score >= 55 else "LOW")
    src = ResearchSource(name=plain_text(data["name"]), url=data["url"], category=data["category"], credibility=level,
                         check_interval_hours=data.get("check_interval_hours", 24), created_by=principal.user.id)
    db.add(src)
    await db.flush()
    _audit(db, principal, "source_added", "research_source", src.id, url=src.url)
    await db.commit()
    return src


async def update_source(db: AsyncSession, principal: Any, source_id: uuid.UUID, data: dict[str, Any]) -> ResearchSource:
    src = await db.get(ResearchSource, source_id, with_for_update=True)
    if src is None:
        raise NotFound("Source not found.")
    for k in ("name", "category", "credibility", "active", "check_interval_hours"):
        if k in data:
            setattr(src, k, data[k])
    _audit(db, principal, "source_updated", "research_source", src.id, fields=sorted(data))
    await db.commit()
    return src


async def delete_source(db: AsyncSession, principal: Any, source_id: uuid.UUID) -> None:
    """Stop watching a source for good. Findings already recorded from it are kept (they just lose the link)."""
    src = await db.get(ResearchSource, source_id, with_for_update=True)
    if src is None:
        raise NotFound("Source not found.")
    _audit(db, principal, "source_deleted", "research_source", src.id, url=src.url, name=src.name)
    await db.delete(src)
    await db.commit()


async def list_findings(db: AsyncSession, params: Any, status: str | None) -> dict[str, Any]:
    stmt = select(ResearchFinding)
    if status:
        stmt = stmt.where(ResearchFinding.status == status)
    return await paginate(db, stmt.order_by(ResearchFinding.created_at.desc()), params)


async def list_reviews(db: AsyncSession, params: Any, status: str | None) -> dict[str, Any]:
    stmt = select(PublishingReview)
    if status:
        stmt = stmt.where(PublishingReview.status == status)
    return await paginate(db, stmt.order_by(PublishingReview.created_at.desc()), params)


# ================================================================================================ schedules
async def list_schedules(db: AsyncSession) -> list[AgentSchedule]:
    return list((await db.scalars(select(AgentSchedule).order_by(AgentSchedule.created_at.desc()))).all())


async def update_schedule(db: AsyncSession, principal: Any, schedule_id: uuid.UUID, data: dict[str, Any]) -> AgentSchedule:
    s = await db.get(AgentSchedule, schedule_id, with_for_update=True)
    if s is None:
        raise NotFound("Schedule not found.")
    if "enabled" in data:
        s.enabled = data["enabled"]
        if s.enabled and s.kind == "INTERVAL" and (s.next_run_at is None or s.next_run_at < utcnow()):
            s.next_run_at = utcnow() + timedelta(minutes=s.interval_minutes or 60)
    if "objective" in data:
        s.objective = plain_text(data["objective"])[:2000]
    if "interval_minutes" in data and s.kind == "INTERVAL":
        if data["interval_minutes"] < 15:
            raise ValidationFailed("Run at most every 15 minutes.")
        s.interval_minutes = data["interval_minutes"]
    _audit(db, principal, "schedule_updated", "agent_schedule", s.id, fields=sorted(data))
    await db.commit()
    return s


async def delete_schedule(db: AsyncSession, principal: Any, schedule_id: uuid.UUID) -> None:
    res = await db.execute(delete(AgentSchedule).where(AgentSchedule.id == schedule_id))
    if not res.rowcount:
        raise NotFound("Schedule not found.")
    _audit(db, principal, "schedule_deleted", "agent_schedule", schedule_id)
    await db.commit()


# ================================================================================================ alerts & metrics
async def list_events(db: AsyncSession, params: Any, severity: str | None, unacknowledged: bool) -> dict[str, Any]:
    stmt = select(AgentEvent)
    if severity:
        stmt = stmt.where(AgentEvent.severity == severity)
    if unacknowledged:
        stmt = stmt.where(AgentEvent.acknowledged_at.is_(None))
    return await paginate(db, stmt.order_by(AgentEvent.created_at.desc()), params)


async def acknowledge_event(db: AsyncSession, principal: Any, event_id: uuid.UUID) -> AgentEvent:
    ev = await db.get(AgentEvent, event_id, with_for_update=True)
    if ev is None:
        raise NotFound("Event not found.")
    ev.acknowledged_by, ev.acknowledged_at = principal.user.id, utcnow()
    await db.commit()
    return ev


async def metrics(db: AsyncSession, days: int) -> dict[str, Any]:
    """Per-agent success rates, completion times, tool usage, approvals and security signals."""
    since = utcnow() - timedelta(days=days)
    names = dict((await db.execute(select(Agent.id, Agent.slug))).all())
    finished = (await db.execute(
        select(AgentTask.agent_id, AgentTask.status, func.count(),
               func.avg(func.extract("epoch", AgentTask.finished_at - AgentTask.created_at)))
        .where(AgentTask.created_at >= since, AgentTask.finished_at.is_not(None))
        .group_by(AgentTask.agent_id, AgentTask.status))).all()
    per: dict[str, dict[str, Any]] = {}
    for agent_id, status, n, secs in finished:
        row = per.setdefault(names.get(agent_id, "?"), {"completed": 0, "failed": 0, "other": 0, "avg_seconds": None})
        key = "completed" if status == TaskStatus.COMPLETED else "failed" if status == TaskStatus.FAILED else "other"
        row[key] += int(n)
        if status == TaskStatus.COMPLETED and secs is not None:
            row["avg_seconds"] = round(float(secs), 1)
    for row in per.values():
        total = row["completed"] + row["failed"] + row["other"]
        row["success_rate"] = round(row["completed"] / total, 3) if total else None
    tools = (await db.execute(select(AgentToolCall.tool, AgentToolCall.decision, func.count())
                              .where(AgentToolCall.created_at >= since)
                              .group_by(AgentToolCall.tool, AgentToolCall.decision))).all()
    tool_usage: dict[str, dict[str, int]] = {}
    for tool, decision, n in tools:
        tool_usage.setdefault(tool, {})[decision] = int(n)
    return {
        "days": days,
        "agents": per,
        "tool_usage": tool_usage,
        "pending_approvals": int(await db.scalar(select(func.count()).select_from(AgentApproval)
                                                 .where(AgentApproval.status == "PENDING")) or 0),
        "flagged_tasks": int(await db.scalar(select(func.count()).select_from(AgentTask)
                                             .where(AgentTask.flagged.is_(True), AgentTask.created_at >= since)) or 0),
        "open_alerts": int(await db.scalar(select(func.count()).select_from(AgentEvent)
                                           .where(AgentEvent.acknowledged_at.is_(None), AgentEvent.severity != "INFO")) or 0),
        "research": dict((await db.execute(select(ResearchFinding.status, func.count())
                                           .group_by(ResearchFinding.status))).all()),
        "delegations": int(await db.scalar(select(func.count()).select_from(AgentTask)
                                           .where(AgentTask.source == "delegation", AgentTask.created_at >= since)) or 0),
    }


async def report_bytes(db: AsyncSession, principal: Any, task_id: uuid.UUID, report_id: str) -> bytes:
    from app.integrations.storage.provider import get_storage

    task = await db.get(AgentTask, task_id)
    if task is None or (task.initiated_by != principal.user.id and not principal.has("agents.read")):
        raise NotFound("Report not found.")
    if not report_id.isalnum() or len(report_id) != 32:
        raise NotFound("Report not found.")
    try:
        return await get_storage().get(f"agent-reports/{task_id}/{report_id}.pdf")
    except Exception as exc:  # noqa: BLE001
        raise NotFound("Report not found.") from exc


def redact_for_display(text: str | None) -> str | None:
    return guard.redact(text)[0] if text else text

