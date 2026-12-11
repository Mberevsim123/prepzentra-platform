"""Central tool registry and the Sprint 1 tools (docs/agents.md §2.3, §10).

A tool is a typed, audited function over an existing module service. Tools never receive raw SQL access, shell
access or credentials. Each declares its risk; PROHIBITED tools cannot be registered at all, so capabilities such as
granting roles, disabling controls or deploying do not exist for agents to call."""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.ai.types import ToolSpec
from app.modules.agents.models import Risk


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass
class EffectivePrincipal:
    """What a tool may act as: the *intersection* of the initiating user's live permissions and the agent's
    service permissions. Existing services that call `principal.has(...)` therefore narrow automatically."""

    user_id: uuid.UUID
    permissions: frozenset[str]

    def has(self, perm: str) -> bool:
        return perm in self.permissions


@dataclass
class ToolContext:
    db: AsyncSession
    principal: EffectivePrincipal
    task_id: uuid.UUID
    agent_slug: str
    depth: int
    user_permissions: frozenset[str] = frozenset()  # the initiator's own (for staff/customer decisions only)


Handler = Callable[[ToolContext, Any], Awaitable[Any]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_model: type[ToolInput]
    handler: Handler
    output_model: type[BaseModel] | None = None  # validated before the result reaches the model
    risk: str = Risk.LOW
    required_permissions: frozenset[str] = frozenset()
    allowed_agents: frozenset[str] | None = None  # None: any agent that lists the tool
    timeout_seconds: float = 20.0
    rate_limit_per_hour: int | None = None
    approval: Literal["policy", "always", "never"] = "policy"  # "policy": derived from risk
    idempotent: bool = True
    audit: bool = True

    def output_schema(self) -> dict[str, Any] | None:
        if self.output_model is None:
            return None
        schema = self.output_model.model_json_schema()
        schema.pop("title", None)
        return schema

    def validate_output(self, payload: Any) -> Any:
        """Reject malformed tool output (a contract violation) instead of passing it to the model."""
        if self.output_model is None:
            return payload
        return self.output_model.model_validate(payload).model_dump(mode="json")

    def spec(self) -> ToolSpec:
        schema = inline_refs(self.input_model.model_json_schema())
        schema.pop("title", None)
        schema.setdefault("additionalProperties", False)
        return ToolSpec(name=self.name, description=self.description, input_schema=schema)


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Self-contained JSON Schema: `$ref`s to `$defs` are expanded in place (Gemini rejects `$defs`/`$ref`, and a
    flat schema is the most portable shape across providers)."""
    defs = schema.get("$defs", {})

    def expand(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                target = defs[node["$ref"].split("/")[-1]]
                return expand({**target, **{k: v for k, v in node.items() if k != "$ref"}})
            return {k: expand(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [expand(v) for v in node]
        return node

    return expand(schema)


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> Tool:
        if not re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*", tool.name) or "__" in tool.name or len(tool.name) > 60:
            raise ValueError(f"Tool names are dotted lowercase words without '__': {tool.name}")
        if tool.risk == Risk.PROHIBITED:
            raise ValueError(f"Prohibited capability cannot be registered as a tool: {tool.name}")
        if tool.risk not in (Risk.LOW, Risk.MEDIUM, Risk.HIGH):
            raise ValueError(f"Unknown risk class for {tool.name}: {tool.risk}")
        if tool.name in self.tools:
            raise ValueError(f"Duplicate tool: {tool.name}")
        self.tools[tool.name] = tool
        return tool

    def get(self, name: str) -> Tool | None:
        return self.tools.get(name)

    def all(self) -> list[Tool]:
        return sorted(self.tools.values(), key=lambda t: t.name)


registry = Registry()
DELEGATE = "agents.delegate"


# ================================================================================================ tool inputs
class SearchIn(ToolInput):
    query: str = Field(min_length=2, max_length=120, description="Words to search for")
    limit: int = Field(default=5, ge=1, le=10)


class NoInput(ToolInput):
    pass


class JobDraftIn(ToolInput):
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(max_length=500)
    description: str = Field(max_length=10_000, description="Plain text; HTML is sanitised by the content service")
    location: str | None = Field(default=None, max_length=120)
    application_deadline: str | None = Field(default=None, description="ISO date, only if stated by an official source")
    external_application_url: HttpUrl | None = Field(default=None, description="Official https application link")
    source_note: str = Field(min_length=3, max_length=300, description="Where this information came from")


class DelegateIn(ToolInput):
    agent: str = Field(min_length=2, max_length=64, description="Slug of the specialist agent")
    objective: str = Field(min_length=5, max_length=2000)


# ================================================================================================ output contracts
class ItemsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int
    items: list[dict[str, Any]]


class CountsOut(BaseModel):
    """Aggregated counts only (no personal data)."""

    model_config = ConfigDict(extra="allow")


class RecordOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    status: str


# ================================================================================================ handlers
async def _search(ctx: ToolContext, args: SearchIn, kind: str) -> dict[str, Any]:
    from app.modules.search import service as search

    res = await search.search(ctx.db, args.query, kind, 1, args.limit)
    return {"total": res.total, "items": [
        {"type": h.type, "title": h.title, "slug": h.slug, "summary": (h.summary or "")[:300],
         **({"price_naira": h.price_kobo / 100} if h.price_kobo is not None else {})} for h in res.items]}


async def catalogue_search(ctx: ToolContext, args: SearchIn) -> dict[str, Any]:
    return await _search(ctx, args, "products")


async def jobs_search(ctx: ToolContext, args: SearchIn) -> dict[str, Any]:
    return await _search(ctx, args, "jobs")


async def ops_dashboard(ctx: ToolContext, args: NoInput) -> dict[str, Any]:
    from app.modules.administration import service as administration

    out = await administration.dashboard(ctx.db, ctx.principal)  # sections filtered by the *effective* principal
    return out.model_dump()


async def finance_work_queue(ctx: ToolContext, args: NoInput) -> dict[str, Any]:
    from app.modules.payments import service as payments

    return await payments.work_queue_counts(ctx.db)  # aggregated counts only; no customer data


async def create_job_draft(ctx: ToolContext, args: JobDraftIn) -> dict[str, Any]:
    from app.modules.content import service as content

    data: dict[str, Any] = {
        "title": args.title, "summary": args.summary, "description": args.description, "location": args.location,
        "external_application_url": str(args.external_application_url) if args.external_application_url else None,
        "change_note": f"Drafted by agent ({ctx.agent_slug}); source: {args.source_note}"[:300],
    }
    if args.application_deadline:
        data["application_deadline"] = args.application_deadline
    job = await content.create_job(ctx.db, ctx.principal.user_id, data)  # always a DRAFT; publishing stays human
    return {"job_id": str(job.id), "slug": job.slug, "status": job.status}


async def _delegate_placeholder(ctx: ToolContext, args: DelegateIn) -> Any:  # executed by the orchestrator
    raise RuntimeError("delegation is handled by the orchestrator")


SEARCH_AGENTS = frozenset({"supervisor", "support", "education", "content", "business-intel", "research", "quality"})

registry.register(Tool(
    name="catalogue.search", description="Search published study materials by keyword. Returns titles, slugs, "
    "summaries and prices.", input_model=SearchIn, handler=catalogue_search, allowed_agents=SEARCH_AGENTS,
    output_model=ItemsOut))
registry.register(Tool(
    name="jobs.search", description="Search published recruitment updates by keyword.", input_model=SearchIn,
    handler=jobs_search, allowed_agents=SEARCH_AGENTS, output_model=ItemsOut))
registry.register(Tool(
    name="ops.dashboard", description="Read-only operational counts: review queues, failed jobs, open support "
    "requests, delivery failures (only sections you are permitted to see).", input_model=NoInput,
    handler=ops_dashboard, required_permissions=frozenset({"admin.access"}), output_model=CountsOut,
    allowed_agents=frozenset({"supervisor", "operations", "security"})))
registry.register(Tool(
    name="finance.work_queue", description="Read-only counts of open reconciliation cases, refunds awaiting action "
    "and ignored webhooks.", input_model=NoInput, handler=finance_work_queue, output_model=CountsOut,
    required_permissions=frozenset({"payments.reconcile"}), allowed_agents=frozenset({"commerce-monitor", "supervisor"})))
registry.register(Tool(
    name="content.create_job_draft", description="Create a DRAFT recruitment update for editorial review. Use only "
    "facts from an official source; never invent deadlines or links. Drafts are never published by agents.",
    input_model=JobDraftIn, handler=create_job_draft, risk=Risk.MEDIUM,
    required_permissions=frozenset({"jobs.create"}), allowed_agents=frozenset({"content", "research"}),
    rate_limit_per_hour=20, idempotent=False, output_model=RecordOut))
registry.register(Tool(
    name=DELEGATE, description="Hand a sub-task to a specialist agent and receive its result. Use for work "
    "outside your own tools.", input_model=DelegateIn, handler=_delegate_placeholder,
    required_permissions=frozenset({"agents.run"}), allowed_agents=frozenset({"supervisor"}), timeout_seconds=600))


from app.modules.agents import toolkit as _toolkit  # noqa: E402,F401  (registers the Sprint 2–5 tools)
