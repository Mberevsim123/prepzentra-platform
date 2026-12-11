"""Agent management API (docs/agents.md §15). Every endpoint is staff-only with a granular permission; changing
what agents may do (activation, kill switch) and approving their actions also require a fresh step-up."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import Principal, require_permission, require_step_up
from app.core.rate_limit import rate_limit
from app.core.schemas import Page, PageParams
from app.modules.agents import service
from app.modules.agents.schemas import (
    AgentOut,
    AgentStatusIn,
    ApprovalDecisionIn,
    ApprovalOut,
    ControlIn,
    ControlOut,
    TaskDetailOut,
    TaskIn,
    TaskOut,
)

admin_router = APIRouter(prefix="/admin/agents", tags=["admin: agents"])


@admin_router.get("", response_model=list[AgentOut])
async def list_agents(principal: Principal = Depends(require_permission("agents.run")), db: AsyncSession = Depends(get_db)):
    return await service.list_agents(db)


@admin_router.patch("/registry/{slug}", response_model=AgentOut)
async def set_agent_status(slug: str, body: AgentStatusIn, principal: Principal = Depends(require_permission("agents.manage")),
                           _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return await service.set_agent_status(db, principal, slug, body.status)


@admin_router.get("/control", response_model=ControlOut)
async def get_control(principal: Principal = Depends(require_permission("agents.read")), db: AsyncSession = Depends(get_db)):
    ctl = await service.get_control(db)
    await db.commit()
    return ControlOut(enabled=ctl.enabled, reason=ctl.reason, updated_at=ctl.updated_at,
                      deployment_enabled=settings.AGENTS_ENABLED)


@admin_router.put("/control", response_model=ControlOut)
async def set_control(body: ControlIn, principal: Principal = Depends(require_permission("agents.manage")),
                      _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    ctl = await service.set_control(db, principal, body.enabled, body.reason)
    return ControlOut(enabled=ctl.enabled, reason=ctl.reason, updated_at=ctl.updated_at,
                      deployment_enabled=settings.AGENTS_ENABLED)


@admin_router.get("/providers")
async def providers(principal: Principal = Depends(require_permission("agents.read"))) -> dict[str, Any]:
    return service.provider_status()


@admin_router.get("/tools")
async def tools(principal: Principal = Depends(require_permission("agents.run"))) -> list[dict[str, Any]]:
    return service.list_tools()


@admin_router.get("/usage")
async def usage(days: int = Query(7, ge=1, le=90), principal: Principal = Depends(require_permission("agents.read")),
                db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await service.usage_summary(db, days)


@admin_router.post("/tasks", response_model=TaskOut, status_code=201,
                   dependencies=[Depends(rate_limit("agent_tasks", 20, 3600))])
async def create_task(body: TaskIn, principal: Principal = Depends(require_permission("agents.run")),
                      db: AsyncSession = Depends(get_db)):
    return await service.create_task(db, principal, agent_slug=body.agent, objective=body.objective,
                                     allowed_tools=body.allowed_tools, priority=body.priority, session_id=body.session_id)


@admin_router.get("/tasks", response_model=Page[TaskOut])
async def list_tasks(params: PageParams = Depends(), status: str | None = Query(None, max_length=24),
                     agent: str | None = Query(None, max_length=64), mine: bool = False,
                     principal: Principal = Depends(require_permission("agents.run")), db: AsyncSession = Depends(get_db)):
    return await service.list_tasks(db, principal, params, status=status, agent=agent, mine=mine)


@admin_router.get("/tasks/{task_id}", response_model=TaskDetailOut)
async def task_detail(task_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.run")),
                      db: AsyncSession = Depends(get_db)):
    return await service.task_detail(db, principal, task_id)


@admin_router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(task_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.run")),
                      db: AsyncSession = Depends(get_db)):
    return await service.cancel_task(db, principal, task_id)


@admin_router.get("/approvals", response_model=Page[ApprovalOut])
async def list_approvals(params: PageParams = Depends(), status: str | None = Query("PENDING", max_length=16),
                         principal: Principal = Depends(require_permission("agents.approve")),
                         db: AsyncSession = Depends(get_db)):
    return await service.list_approvals(db, params, status)


@admin_router.post("/approvals/{approval_id}/decide", response_model=ApprovalOut)
async def decide(approval_id: uuid.UUID, body: ApprovalDecisionIn,
                 principal: Principal = Depends(require_permission("agents.approve")),
                 _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return await service.decide_approval(db, principal, approval_id, body.decision, body.note)


# ================================================================================================ Sprint 2–6 endpoints
from fastapi import Response  # noqa: E402

from app.core.dependencies import require_principal  # noqa: E402
from app.modules.agents import admin, research  # noqa: E402
from app.modules.agents.schemas import (  # noqa: E402
    AgentCreateIn,
    AgentDetailOut,
    AgentUpdateIn,
    AssistantIn,
    AssistantOut,
    DocumentIn,
    DocumentOut,
    EventOut,
    FindingDecisionIn,
    FindingOut,
    MemoryIn,
    MemoryOut,
    PermissionsIn,
    ReviewOut,
    ScheduleIn,
    ScheduleOut,
    ScheduleUpdateIn,
    SessionOut,
    SourceIn,
    SourceOut,
    SourceUpdateIn,
    ToolsIn,
)


def _detail(agent: Any) -> AgentDetailOut:
    return AgentDetailOut(id=agent.id, slug=agent.slug, name=agent.name, description=agent.description,
                          status=agent.status, permissions=agent.permissions, allowed_tools=agent.allowed_tools,
                          provider_preference=agent.provider_preference, max_steps=agent.max_steps,
                          system_prompt=agent.system_prompt, is_builtin=agent.is_builtin,
                          daily_budget_usd=float(agent.daily_budget_usd) if agent.daily_budget_usd is not None else None)


# ---- agent registry & configuration
@admin_router.get("/registry/{slug}", response_model=AgentDetailOut)
async def agent_detail(slug: str, principal: Principal = Depends(require_permission("agents.read")),
                       db: AsyncSession = Depends(get_db)):
    return _detail(await admin._agent(db, slug))


@admin_router.delete("/registry/{slug}", status_code=204)
async def delete_agent(slug: str, principal: Principal = Depends(require_permission("agents.manage")),
                       _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)) -> None:
    await admin.delete_agent(db, principal, slug)


@admin_router.post("/registry", response_model=AgentDetailOut, status_code=201)
async def register_agent(body: AgentCreateIn, principal: Principal = Depends(require_permission("agents.manage")),
                         _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return _detail(await admin.create_agent(db, principal, body.model_dump()))


@admin_router.put("/registry/{slug}/config", response_model=AgentDetailOut)
async def configure_agent(slug: str, body: AgentUpdateIn, principal: Principal = Depends(require_permission("agents.manage")),
                          _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return _detail(await admin.update_agent(db, principal, slug, body.model_dump(exclude_unset=True)))


@admin_router.put("/registry/{slug}/capabilities", response_model=AgentDetailOut)
async def set_capabilities(slug: str, body: ToolsIn, principal: Principal = Depends(require_permission("agents.manage")),
                           _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return _detail(await admin.set_capabilities(db, principal, slug, body.tools))


@admin_router.put("/registry/{slug}/permissions", response_model=AgentDetailOut)
async def set_permissions(slug: str, body: PermissionsIn, principal: Principal = Depends(require_permission("agents.manage")),
                          _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    return _detail(await admin.set_permissions(db, principal, slug, body.permissions))


# ---- sessions & memory
@admin_router.get("/sessions", response_model=Page[SessionOut])
async def sessions(params: PageParams = Depends(), principal: Principal = Depends(require_permission("agents.run")),
                   db: AsyncSession = Depends(get_db)):
    return await admin.list_sessions(db, principal, params)


@admin_router.get("/memories", response_model=Page[MemoryOut])
async def memories(params: PageParams = Depends(), scope: str | None = Query(None, max_length=8),
                   principal: Principal = Depends(require_permission("agents.run")), db: AsyncSession = Depends(get_db)):
    return await admin.list_memories(db, principal, params, scope)


@admin_router.post("/memories", response_model=MemoryOut, status_code=201)
async def add_memory(body: MemoryIn, principal: Principal = Depends(require_permission("agents.manage")),
                     db: AsyncSession = Depends(get_db)):
    return await admin.add_org_memory(db, principal, body.content, body.sensitivity)


@admin_router.delete("/memories/{memory_id}", status_code=204)
async def delete_memory(memory_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.run")),
                        db: AsyncSession = Depends(get_db)) -> Response:
    await admin.delete_memory(db, principal, memory_id)
    return Response(status_code=204)


# ---- knowledge base
@admin_router.get("/knowledge", response_model=Page[DocumentOut])
async def documents(params: PageParams = Depends(), principal: Principal = Depends(require_permission("agents.read")),
                    db: AsyncSession = Depends(get_db)):
    return await admin.list_documents(db, params)


@admin_router.post("/knowledge", response_model=DocumentOut, status_code=201)
async def add_document(body: DocumentIn, principal: Principal = Depends(require_permission("agents.manage")),
                       db: AsyncSession = Depends(get_db)):
    return await admin.add_document(db, principal, body.model_dump())


@admin_router.delete("/knowledge/{doc_id}", status_code=204)
async def delete_document(doc_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.manage")),
                          db: AsyncSession = Depends(get_db)) -> Response:
    await admin.delete_document(db, principal, doc_id)
    return Response(status_code=204)


# ---- research & publishing
@admin_router.get("/research/sources", response_model=list[SourceOut])
async def sources(principal: Principal = Depends(require_permission("jobs.create")), db: AsyncSession = Depends(get_db)):
    return await admin.list_sources(db)


@admin_router.post("/research/sources", response_model=SourceOut, status_code=201)
async def add_source(body: SourceIn, principal: Principal = Depends(require_permission("jobs.publish")),
                     db: AsyncSession = Depends(get_db)):
    return await admin.add_source(db, principal, body.model_dump())


@admin_router.delete("/research/sources/{source_id}", status_code=204)
async def delete_source(source_id: uuid.UUID, principal: Principal = Depends(require_permission("jobs.publish")),
                        db: AsyncSession = Depends(get_db)) -> None:
    await admin.delete_source(db, principal, source_id)


@admin_router.patch("/research/sources/{source_id}", response_model=SourceOut)
async def update_source(source_id: uuid.UUID, body: SourceUpdateIn,
                        principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    return await admin.update_source(db, principal, source_id, body.model_dump(exclude_unset=True))


@admin_router.get("/research/findings", response_model=Page[FindingOut])
async def findings(params: PageParams = Depends(), status: str | None = Query(None, max_length=16),
                   principal: Principal = Depends(require_permission("jobs.create")), db: AsyncSession = Depends(get_db)):
    return await admin.list_findings(db, params, status)


@admin_router.post("/research/findings/{finding_id}/decision", response_model=FindingOut)
async def decide_finding(finding_id: uuid.UUID, body: FindingDecisionIn,
                         principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    return await research.set_finding_status(db, principal, finding_id, body.status, body.note)


@admin_router.get("/research/reviews", response_model=Page[ReviewOut])
async def reviews(params: PageParams = Depends(), status: str | None = Query("PENDING", max_length=16),
                  principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    return await admin.list_reviews(db, params, status)


@admin_router.post("/research/reviews/{review_id}/decide", response_model=ReviewOut)
async def decide_review(review_id: uuid.UUID, body: ApprovalDecisionIn,
                        principal: Principal = Depends(require_permission("jobs.publish")), db: AsyncSession = Depends(get_db)):
    return await research.decide_review(db, principal, review_id, body.decision == "APPROVE", body.note)


# ---- schedules
@admin_router.get("/schedules", response_model=list[ScheduleOut])
async def schedules(principal: Principal = Depends(require_permission("agents.read")), db: AsyncSession = Depends(get_db)):
    return await admin.list_schedules(db)


@admin_router.post("/schedules", response_model=ScheduleOut, status_code=201)
async def create_schedule(body: ScheduleIn, principal: Principal = Depends(require_permission("agents.manage")),
                          _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    s = await service.create_schedule_for(db, created_by=principal.user.id, agent_slug=body.agent, name=body.name,
                                          objective=body.objective, kind=body.kind, interval_minutes=body.interval_minutes,
                                          event_type=body.event_type)
    await db.commit()
    return s


@admin_router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
async def update_schedule(schedule_id: uuid.UUID, body: ScheduleUpdateIn,
                          principal: Principal = Depends(require_permission("agents.manage")), db: AsyncSession = Depends(get_db)):
    return await admin.update_schedule(db, principal, schedule_id, body.model_dump(exclude_unset=True))


@admin_router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(schedule_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.manage")),
                          db: AsyncSession = Depends(get_db)) -> Response:
    await admin.delete_schedule(db, principal, schedule_id)
    return Response(status_code=204)


@admin_router.get("/schedules/events")
async def triggerable_events(principal: Principal = Depends(require_permission("agents.read"))) -> list[str]:
    return list(service.TRIGGERABLE_EVENTS)


# ---- monitoring
@admin_router.get("/events", response_model=Page[EventOut])
async def agent_events(params: PageParams = Depends(), severity: str | None = Query(None, max_length=16),
                       unacknowledged: bool = False, principal: Principal = Depends(require_permission("agents.read")),
                       db: AsyncSession = Depends(get_db)):
    return await admin.list_events(db, params, severity, unacknowledged)


@admin_router.post("/events/{event_id}/acknowledge", response_model=EventOut)
async def acknowledge(event_id: uuid.UUID, principal: Principal = Depends(require_permission("agents.read")),
                      db: AsyncSession = Depends(get_db)):
    return await admin.acknowledge_event(db, principal, event_id)


@admin_router.get("/metrics")
async def agent_metrics(days: int = Query(7, ge=1, le=90), principal: Principal = Depends(require_permission("agents.read")),
                        db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await admin.metrics(db, days)


@admin_router.get("/tasks/{task_id}/reports/{report_id}")
async def download_report(task_id: uuid.UUID, report_id: str, principal: Principal = Depends(require_permission("agents.run")),
                          db: AsyncSession = Depends(get_db)) -> Response:
    data = await admin.report_bytes(db, principal, task_id, report_id)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="agent-report-{report_id[:8]}.pdf"'})


# ================================================================================================ customer assistant
assistant_router = APIRouter(prefix="/assistant", tags=["assistant"])


@assistant_router.post("/ask", response_model=AssistantOut, status_code=202,
                       dependencies=[Depends(rate_limit("assistant", 20, 3600))])
async def ask(body: AssistantIn, principal: Principal = Depends(require_permission("assistant.use")),
              db: AsyncSession = Depends(get_db)):
    return await service.create_assistant_task(db, principal, body.question, body.session_id)


@assistant_router.get("/answers/{task_id}", response_model=AssistantOut)
async def answer(task_id: uuid.UUID, principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)):
    return await service.get_own_task(db, principal.user.id, task_id)


# ================================================================================================ form assistance
from pydantic import Field  # noqa: E402

from app.core.exceptions import Forbidden  # noqa: E402
from app.core.schemas import StrictModel  # noqa: E402


class MaterialAssistIn(StrictModel):
    brief: str = Field(default="", max_length=3000)
    current: dict[str, Any] = Field(default_factory=dict)
    product_id: uuid.UUID | None = None


@admin_router.post("/assist/material", dependencies=[Depends(rate_limit("agent_form_assist", 30, 3600))])
async def assist_material(body: MaterialAssistIn, principal: Principal = Depends(require_permission("admin.access")),
                          db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Draft material form fields for the admin to review. Nothing is saved."""
    from app.modules.agents import assist

    needed = "products.update" if body.product_id else "products.create"
    if not principal.has(needed):
        raise Forbidden()
    return await assist.draft_material(db, principal, brief=body.brief, current=body.current, product_id=body.product_id)


# ================================================================================================ live answers (SSE)
import asyncio  # noqa: E402
import json as _json  # noqa: E402
import time as _time  # noqa: E402

from fastapi import Request  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402

from app.modules.agents import live  # noqa: E402
from app.modules.agents.models import TERMINAL  # noqa: E402

STREAM_MAX_SECONDS = 600
STREAM_BLOCK_MS = 15000


def _sse(task_id: uuid.UUID, status: str, request: Request) -> StreamingResponse:
    """Relay a task's live events. Replays from Last-Event-ID (or the start), pings while idle, ends on `done`."""
    last_id = request.headers.get("last-event-id") or "0"
    if not all(c.isdigit() or c == "-" for c in last_id):
        last_id = "0"
    finished = status in TERMINAL

    async def events():
        nonlocal last_id
        started = _time.monotonic()
        yield "retry: 3000\n\n"
        while _time.monotonic() - started < STREAM_MAX_SECONDS:
            if await request.is_disconnected():
                return
            try:
                batch = await live.read(task_id, last_id, 0 if finished else STREAM_BLOCK_MS)
            except Exception:  # noqa: BLE001 - Redis unavailable: tell the page to fall back to polling
                yield "event: unavailable\ndata: {}\n\n"
                return
            if not batch:
                if finished:  # nothing (left) to replay for a finished task
                    yield f"event: done\ndata: {_json.dumps({'status': status})}\n\n"
                    return
                yield ": ping\n\n"
                continue
            for entry_id, event in batch:
                last_id = entry_id
                kind = event.pop("type", "message")
                yield f"id: {entry_id}\nevent: {kind}\ndata: {_json.dumps(event)}\n\n"
                if kind == "done":
                    return
            await asyncio.sleep(0)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@assistant_router.get("/answers/{task_id}/stream")
async def answer_stream(task_id: uuid.UUID, request: Request, principal: Principal = Depends(require_principal),
                        db: AsyncSession = Depends(get_db)):
    task = await service.get_own_task(db, principal.user.id, task_id)  # 404 unless it is this user's question
    status = task.status if hasattr(task, "status") else task["status"]
    await db.rollback()  # release the connection: the stream may stay open for minutes
    return _sse(task_id, status, request)


@admin_router.get("/tasks/{task_id}/stream")
async def task_stream(task_id: uuid.UUID, request: Request,
                      principal: Principal = Depends(require_permission("agents.run")),
                      db: AsyncSession = Depends(get_db)):
    task = await service.get_task(db, principal, task_id)  # same visibility rules as the task page
    status = task.status
    await db.rollback()
    return _sse(task_id, status, request)
