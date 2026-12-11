from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.schemas import StrictModel
from app.core.text import professional_text


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    slug: str
    name: str
    description: str
    status: str
    permissions: list[str]
    allowed_tools: list[str]
    provider_preference: str | None
    max_steps: int | None
    is_builtin: bool = True


class AgentStatusIn(StrictModel):
    status: Literal["ACTIVE", "INACTIVE"]


class ControlOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    enabled: bool
    reason: str | None
    updated_at: datetime
    deployment_enabled: bool = False


class ControlIn(StrictModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=300)


class TaskIn(StrictModel):
    session_id: uuid.UUID | None = None
    agent: str = Field(min_length=2, max_length=64)
    objective: str = Field(min_length=5, max_length=4000)
    allowed_tools: list[str] | None = Field(default=None, max_length=20)
    priority: int = Field(default=5, ge=1, le=9)


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    agent_id: uuid.UUID
    initiated_by: uuid.UUID | None
    parent_id: uuid.UUID | None
    depth: int
    objective: str
    status: str
    priority: int
    deadline_at: datetime
    max_steps: int
    steps_used: int
    token_budget: int
    tokens_used: int
    cost_budget_usd: float
    cost_used_usd: float
    provider: str | None
    result: str | None
    error_code: str | None
    error_message: str | None
    flagged: bool
    attempts: int
    source: str
    session_id: uuid.UUID | None
    plan: dict[str, Any] | None
    required_permissions: list[str] | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    # Defence in depth: whatever produced the text (an older worker, an imported record), clients always receive
    # clean, professional plain text.
    @field_validator('result', 'error_message', mode="after")
    @classmethod
    def _professional(cls, v):  # type: ignore[no-untyped-def]
        return professional_text(v) if isinstance(v, str) and v else v

    @model_validator(mode="after")
    def _plan_not_a_copy_of_result(self):  # type: ignore[no-untyped-def]
        """A "plan" that merely repeats the final answer adds nothing (older workers stored it that way)."""
        if isinstance(self.plan, dict) and self.result and (self.plan.get("approach") or "").strip() == self.result.strip():
            self.plan = {**self.plan, "approach": None}
        return self

    @field_validator("plan", mode="after")
    @classmethod
    def _clean_plan(cls, v):  # type: ignore[no-untyped-def]
        if isinstance(v, dict) and isinstance(v.get("approach"), str):
            return {**v, "approach": professional_text(v["approach"])}
        return v



class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    seq: int
    provider: str
    model: str
    stop_reason: str
    summary: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    created_at: datetime

    # Defence in depth: whatever produced the text (an older worker, an imported record), clients always receive
    # clean, professional plain text.
    @field_validator('summary', mode="after")
    @classmethod
    def _professional(cls, v):  # type: ignore[no-untyped-def]
        return professional_text(v) if isinstance(v, str) and v else v



class ToolCallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    call_id: str
    tool: str
    risk: str | None
    arguments: dict[str, Any]
    decision: str
    reason: str | None
    output: str | None
    duration_ms: int | None
    flagged: bool
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    task_id: uuid.UUID
    tool: str
    risk: str
    arguments: dict[str, Any]
    status: str
    requested_at: datetime
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    note: str | None


class ApprovalDecisionIn(StrictModel):
    decision: Literal["APPROVE", "REJECT"]
    note: str | None = Field(default=None, max_length=500)


class TaskDetailOut(BaseModel):
    task: TaskOut
    agent_slug: str | None
    context: dict[str, Any] | None = None
    messages: list[MessageOut] = []
    steps: list[StepOut]
    tool_calls: list[ToolCallOut]
    approvals: list[ApprovalOut]
    children: list[TaskOut]


# ================================================================================================ Sprint 2–6 schemas
SLUG = r"^[a-z][a-z0-9\-]{1,62}[a-z0-9]$"


class AgentCreateIn(StrictModel):
    slug: str = Field(pattern=SLUG)
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=10, max_length=500)
    system_prompt: str = Field(min_length=20, max_length=8000)
    tools: list[str] = Field(default_factory=list, max_length=40)
    provider_preference: Literal["anthropic", "openai", "gemini", "groq"] | None = None
    max_steps: int | None = Field(default=None, ge=1, le=30)
    daily_budget_usd: Decimal | None = Field(default=None, ge=0, le=1000)


class AgentUpdateIn(StrictModel):
    name: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, min_length=10, max_length=500)
    system_prompt: str | None = Field(default=None, min_length=20, max_length=8000)
    provider_preference: Literal["anthropic", "openai", "gemini", "groq"] | None = None
    max_steps: int | None = Field(default=None, ge=1, le=30)
    daily_budget_usd: Decimal | None = Field(default=None, ge=0, le=1000)


class ToolsIn(StrictModel):
    tools: list[str] = Field(max_length=40)


class PermissionsIn(StrictModel):
    permissions: list[str] = Field(max_length=40)


class AgentDetailOut(AgentOut):
    system_prompt: str
    daily_budget_usd: float | None
    is_builtin: bool


class AssistantIn(StrictModel):
    question: str = Field(min_length=3, max_length=2000)
    session_id: uuid.UUID | None = None


class AssistantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    session_id: uuid.UUID | None
    status: str
    objective: str
    result: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None

    # Defence in depth: whatever produced the text (an older worker, an imported record), clients always receive
    # clean, professional plain text.
    @field_validator('result', 'error_message', mode="after")
    @classmethod
    def _professional(cls, v):  # type: ignore[no-untyped-def]
        return professional_text(v) if isinstance(v, str) and v else v



class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    agent_id: uuid.UUID
    title: str
    summary: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    scope: str
    owner_user_id: uuid.UUID | None
    agent_id: uuid.UUID | None
    content: str
    provenance: str
    trust: str
    sensitivity: str
    created_at: datetime
    expires_at: datetime


class MemoryIn(StrictModel):
    content: str = Field(min_length=3, max_length=2000)
    sensitivity: Literal["PUBLIC", "INTERNAL", "CONFIDENTIAL"] = "INTERNAL"


class DocumentIn(StrictModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=20, max_length=500_000)
    visibility: Literal["PUBLIC", "STAFF", "RESTRICTED"] = "STAFF"
    required_permission: str | None = Field(default=None, max_length=64)
    sensitivity: Literal["PUBLIC", "INTERNAL", "CONFIDENTIAL"] = "INTERNAL"
    source_url: str | None = Field(default=None, max_length=500)
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    source_url: str | None
    visibility: str
    required_permission: str | None
    sensitivity: str
    provenance: str
    created_at: datetime
    expires_at: datetime | None


class SourceIn(StrictModel):
    name: str = Field(min_length=3, max_length=200)
    url: str = Field(pattern=r"^https?://", max_length=500)
    category: Literal["nursing", "admissions", "recruitment", "graduate_trainee", "aptitude_test", "exam_registration",
                      "scholarship", "policy"]
    credibility: Literal["HIGH", "MEDIUM", "LOW"] | None = None
    check_interval_hours: int = Field(default=24, ge=1, le=720)


class SourceUpdateIn(StrictModel):
    name: str | None = Field(default=None, min_length=3, max_length=200)
    category: str | None = Field(default=None, max_length=40)
    credibility: Literal["HIGH", "MEDIUM", "LOW"] | None = None
    active: bool | None = None
    check_interval_hours: int | None = Field(default=None, ge=1, le=720)


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    url: str
    category: str
    credibility: str
    active: bool
    check_interval_hours: int
    last_checked_at: datetime | None
    last_status: str | None


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    url: str
    title: str
    summary: str
    category: str | None
    published_at: datetime | None
    deadline_at: datetime | None
    application_url: str | None
    credibility_score: int
    fraud_signals: list[str]
    status: str
    job_id: uuid.UUID | None
    verification_note: str | None
    created_at: datetime


class FindingDecisionIn(StrictModel):
    status: Literal["VERIFIED", "REJECTED"]
    note: str | None = Field(default=None, max_length=500)


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    job_id: uuid.UUID
    finding_id: uuid.UUID | None
    status: str
    checks: dict[str, Any]
    reviewer_id: uuid.UUID | None
    decided_at: datetime | None
    note: str | None
    created_at: datetime


class ScheduleIn(StrictModel):
    agent: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=3, max_length=120)
    objective: str = Field(min_length=10, max_length=2000)
    kind: Literal["INTERVAL", "EVENT"]
    interval_minutes: int | None = Field(default=None, ge=15, le=43_200)
    event_type: str | None = Field(default=None, max_length=80)


class ScheduleUpdateIn(StrictModel):
    enabled: bool | None = None
    objective: str | None = Field(default=None, min_length=10, max_length=2000)
    interval_minutes: int | None = Field(default=None, ge=15, le=43_200)


class ScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    agent_id: uuid.UUID
    name: str
    objective: str
    kind: str
    interval_minutes: int | None
    event_type: str | None
    enabled: bool
    created_by: uuid.UUID
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_task_id: uuid.UUID | None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    type: str
    severity: str
    agent_id: uuid.UUID | None
    task_id: uuid.UUID | None
    message: str
    details: dict[str, Any]
    acknowledged_at: datetime | None
    created_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    schema_version: int
    from_task_id: uuid.UUID
    to_task_id: uuid.UUID | None
    payload: dict[str, Any]
    created_at: datetime


TaskDetailOut.model_rebuild()
