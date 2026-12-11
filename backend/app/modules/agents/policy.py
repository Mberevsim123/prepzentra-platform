"""Deterministic access policy for agent tool calls (docs/agents.md §2.3). The model never decides access.

A call is allowed only when every source agrees:
  1. the initiating user's *current* permissions (reloaded from the database, user must be ACTIVE),
  2. the agent's service permissions,
  3. the tool's required permissions,
  4. the tool's allowed agents AND the agent's allowed tools,
  5. the task's own tool restriction, if any,
  6. system policy: kill switch, agent active, risk class, rate limit.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import utcnow
from app.modules.agents.models import (
    Agent,
    AgentControl,
    AgentStatus,
    AgentTask,
    AgentToolCall,
    Decision,
    Risk,
)
from app.modules.agents.tools import EffectivePrincipal, Tool, registry


@dataclass(frozen=True)
class Verdict:
    decision: str
    reason: str
    tool: Tool | None = None
    args: Any = None

    @property
    def allowed(self) -> bool:
        return self.decision == Decision.ALLOWED


async def agents_enabled(db: AsyncSession) -> tuple[bool, str | None]:
    if not settings.AGENTS_ENABLED:
        return False, "Agents are disabled in this deployment (AGENTS_ENABLED=false)."
    ctl = await db.get(AgentControl, 1, populate_existing=True)
    if ctl is not None and not ctl.enabled:
        return False, f"Agents are stopped by the kill switch{': ' + ctl.reason if ctl.reason else ''}."
    return True, None


async def live_user_permissions(db: AsyncSession, user_id: uuid.UUID | None) -> frozenset[str] | None:
    """The initiator's permissions as they are *now* (a direct query, never a cached object); None if the user is
    missing or not active, which stops every tool call of their tasks immediately."""
    from app.modules.identity.models import User, UserStatus

    if user_id is None:
        return None
    status = await db.scalar(select(User.status).where(User.id == user_id))
    if status != UserStatus.ACTIVE:
        return None
    rows = await db.execute(text(
        "SELECT DISTINCT p.code FROM user_roles ur "
        "JOIN role_permissions rp ON rp.role_id = ur.role_id "
        "JOIN permissions p ON p.id = rp.permission_id WHERE ur.user_id = :uid"), {"uid": user_id})
    return frozenset(r[0] for r in rows)


def effective_principal(user_id: uuid.UUID, user_perms: frozenset[str], agent: Agent) -> EffectivePrincipal:
    return EffectivePrincipal(user_id=user_id, permissions=user_perms & frozenset(agent.permissions))


def tool_reachable(tool: Tool, agent: Agent, task: AgentTask, eff: EffectivePrincipal) -> str | None:
    """Static checks (sources 2–5). Returns a refusal reason, or None when reachable."""
    if tool.name not in agent.allowed_tools:
        return f"Tool {tool.name} is not assigned to agent {agent.slug}."
    if tool.allowed_agents is not None and agent.slug not in tool.allowed_agents:
        return f"Tool {tool.name} may not be used by agent {agent.slug}."
    if task.allowed_tools is not None and tool.name not in task.allowed_tools:
        return f"Tool {tool.name} is not permitted for this task."
    missing = sorted(p for p in tool.required_permissions if not eff.has(p))
    if missing:
        return f"Missing permission(s) for {tool.name}: {', '.join(missing)}."
    return None


def visible_tools(agent: Agent, task: AgentTask, eff: EffectivePrincipal) -> list[Tool]:
    """Only tools the call could be authorised for are shown to the model (less surface for abuse)."""
    out = []
    for name in agent.allowed_tools:
        tool = registry.get(name)
        if tool and tool_reachable(tool, agent, task, eff) is None:
            out.append(tool)
    return out


def needs_approval(tool: Tool) -> bool:
    if tool.approval == "always" or tool.risk == Risk.HIGH:
        return True
    if tool.approval == "never":
        return False
    return tool.risk == Risk.MEDIUM and settings.AGENT_MEDIUM_RISK_POLICY == "approve"


async def _rate_limited(db: AsyncSession, tool: Tool) -> bool:
    if not tool.rate_limit_per_hour:
        return False
    since = utcnow() - timedelta(hours=1)
    n = await db.scalar(select(func.count()).select_from(AgentToolCall).where(
        AgentToolCall.tool == tool.name, AgentToolCall.decision == Decision.ALLOWED, AgentToolCall.created_at >= since))
    return (n or 0) >= tool.rate_limit_per_hour


async def authorise(db: AsyncSession, *, agent: Agent, task: AgentTask, name: str, arguments: dict[str, Any],
                    approved: bool = False) -> Verdict:
    """Decide one tool call. `approved=True` is passed only after a human approved this exact call; every other
    check is re-run anyway (permissions may have changed while the call waited)."""
    ok, why = await agents_enabled(db)
    if not ok:
        return Verdict(Decision.DENIED, why or "Agents are disabled.")
    if agent.status != AgentStatus.ACTIVE:
        return Verdict(Decision.DENIED, f"Agent {agent.slug} is inactive.")
    tool = registry.get(name)
    if tool is None:
        return Verdict(Decision.DENIED, f"Unknown tool: {name}.")
    user_perms = await live_user_permissions(db, task.initiated_by)
    if user_perms is None:
        return Verdict(Decision.DENIED, "The user who started this task is no longer active.", tool)
    eff = effective_principal(task.initiated_by, user_perms, agent)  # type: ignore[arg-type]
    if (reason := tool_reachable(tool, agent, task, eff)) is not None:
        return Verdict(Decision.DENIED, reason, tool)
    try:
        args = tool.input_model.model_validate(arguments)
    except ValidationError as exc:
        errors = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in exc.errors()[:5])
        return Verdict(Decision.DENIED, f"Invalid input for {name}: {errors}"[:300], tool)
    if await _rate_limited(db, tool):
        return Verdict(Decision.DENIED, f"Rate limit reached for {name}; try later.", tool)
    if needs_approval(tool) and not approved:
        return Verdict(Decision.APPROVAL_REQUIRED, f"{tool.risk.title()}-risk action requires human approval.", tool, args)
    return Verdict(Decision.ALLOWED, "Allowed by policy.", tool, args)
