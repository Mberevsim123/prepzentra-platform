"""Agent persistence (docs/agents.md §2.2). Sprint 1 tables: service identities, the kill switch, durable tasks
with their steps, tool calls, approvals and usage. Context, memory and knowledge tables arrive in Sprint 2."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, Timestamps, UUIDPk, check_in
from app.core.time import utcnow


class AgentStatus:
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class TaskStatus:
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    VALIDATING = "VALIDATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


TASK_STATUSES = tuple(v for k, v in vars(TaskStatus).items() if not k.startswith("_"))
TERMINAL = frozenset({TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.EXPIRED})

# Allowed transitions; anything else is a bug and is rejected by the task engine.
TRANSITIONS: dict[str, frozenset[str]] = {
    TaskStatus.CREATED: frozenset({TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.QUEUED: frozenset({TaskStatus.PLANNING, TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.EXPIRED,
                                  TaskStatus.FAILED}),
    TaskStatus.PLANNING: frozenset({TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset({TaskStatus.AWAITING_APPROVAL, TaskStatus.VALIDATING, TaskStatus.QUEUED,
                                   TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.EXPIRED}),
    TaskStatus.AWAITING_APPROVAL: frozenset({TaskStatus.QUEUED, TaskStatus.CANCELLED, TaskStatus.EXPIRED,
                                             TaskStatus.FAILED}),
    TaskStatus.VALIDATING: frozenset({TaskStatus.COMPLETED, TaskStatus.FAILED}),
}


class Risk:
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    PROHIBITED = "PROHIBITED"


class Decision:
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    FAILED = "FAILED"


class ApprovalStatus:
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class Agent(UUIDPk, Timestamps, Base):
    """A service identity. `permissions` and `allowed_tools` cap what the agent may ever do, whoever asks."""

    __tablename__ = "agents"
    __table_args__ = (CheckConstraint(check_in("status", (AgentStatus.ACTIVE, AgentStatus.INACTIVE)), name="status_valid"),)

    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=AgentStatus.INACTIVE, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    provider_preference: Mapped[str | None] = mapped_column(String(32))
    max_steps: Mapped[int | None] = mapped_column(Integer)
    daily_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))  # per-agent ceiling (None: global only)
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    permission_rows: Mapped[list[AgentPermission]] = relationship(lazy="selectin", cascade="all, delete-orphan",
                                                                  order_by="AgentPermission.permission_code")
    capability_rows: Mapped[list[AgentCapability]] = relationship(lazy="selectin", cascade="all, delete-orphan",
                                                                  order_by="AgentCapability.tool")

    @property
    def permissions(self) -> list[str]:
        return [r.permission_code for r in self.permission_rows]

    @property
    def allowed_tools(self) -> list[str]:
        return [r.tool for r in self.capability_rows if r.enabled]


class AgentPermission(Base):
    """Service permissions of an agent (the agent side of the permission intersection)."""

    __tablename__ = "agent_permissions"
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(ForeignKey("permissions.code", ondelete="CASCADE"), primary_key=True)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AgentCapability(Base):
    """A registered tool an agent may use."""

    __tablename__ = "agent_capabilities"
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), primary_key=True)
    tool: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AgentControl(Base):
    """Single-row runtime kill switch (id is always 1)."""

    __tablename__ = "agent_controls"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)


class AgentTask(UUIDPk, Timestamps, Base):
    __tablename__ = "agent_tasks"
    __table_args__ = (
        CheckConstraint(check_in("status", TASK_STATUSES), name="status_valid"),
        CheckConstraint("depth >= 0", name="depth_non_negative"),
        CheckConstraint("tokens_used >= 0 AND steps_used >= 0", name="usage_non_negative"),
        Index("ix_agent_tasks_status_lease", "status", "lease_until"),
        Index("ix_agent_tasks_queue", "status", "priority", "created_at"),
        Index("ix_agent_tasks_initiator_created", "initiated_by", "created_at"),
        Index("ix_agent_tasks_parent", "parent_id"),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="RESTRICT"), nullable=False)
    initiated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"))
    depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=TaskStatus.CREATED, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(nullable=False)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    token_budget: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_used_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal("0"), nullable=False)
    steps_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    allowed_tools: Mapped[list[str] | None] = mapped_column(JSONB)  # task-level restriction (subset)
    provider: Mapped[str | None] = mapped_column(String(32))  # sticky provider once the first call succeeds
    conversation: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    result: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # possible prompt injection seen
    lease_until: Mapped[datetime | None]  # a RUNNING task whose lease passed is recovered by the scheduler
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # recorded in PLANNING: tools, permissions, approach
    required_permissions: Mapped[list[str] | None] = mapped_column(JSONB)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_sessions.id", ondelete="SET NULL"))
    context_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_contexts.id", ondelete="SET NULL",
                                                                    use_alter=True))
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_schedules.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)  # manual|schedule|event|delegation|assistant
    run_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # times queued (retries, resumes)
    not_before: Mapped[datetime | None]  # earliest time the scheduler may run it (retry back-off)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]


class AgentTaskStep(UUIDPk, Base):
    """One model call. Stores a sanitised summary of the visible output, never private reasoning."""

    __tablename__ = "agent_task_steps"
    __table_args__ = (UniqueConstraint("task_id", "seq"),)

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    stop_reason: Mapped[str] = mapped_column(String(24), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=Decimal("0"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AgentToolCall(UUIDPk, Base):
    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        UniqueConstraint("task_id", "call_id"),  # idempotency: a model call id is executed at most once
        CheckConstraint(check_in("decision", (Decision.ALLOWED, Decision.DENIED, Decision.APPROVAL_REQUIRED,
                                              Decision.FAILED)), name="decision_valid"),
        Index("ix_agent_tool_calls_tool_created", "tool", "created_at"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False)
    step_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_task_steps.id", ondelete="CASCADE"))
    call_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tool: Mapped[str] = mapped_column(String(80), nullable=False)
    risk: Mapped[str | None] = mapped_column(String(16))
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300))
    output: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class AgentApproval(UUIDPk, Base):
    __tablename__ = "agent_approvals"
    __table_args__ = (
        CheckConstraint(check_in("status", (ApprovalStatus.PENDING, ApprovalStatus.APPROVED, ApprovalStatus.REJECTED,
                                            ApprovalStatus.EXPIRED)), name="status_valid"),
        UniqueConstraint("tool_call_id"),
        Index("ix_agent_approvals_status_requested", "status", "requested_at"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False)
    tool_call_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tool_calls.id", ondelete="CASCADE"), nullable=False)
    tool: Mapped[str] = mapped_column(String(80), nullable=False)
    risk: Mapped[str] = mapped_column(String(16), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default=ApprovalStatus.PENDING, nullable=False)
    applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # outcome fed back to the task
    requested_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(String(500))


class AgentUsageRecord(UUIDPk, Base):
    __tablename__ = "agent_usage_records"
    __table_args__ = (Index("ix_agent_usage_records_created", "created_at"),)

    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 6), nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


# ================================================================================================ Sprint 2: context
class Sensitivity:
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"


SENSITIVITIES = (Sensitivity.PUBLIC, Sensitivity.INTERNAL, Sensitivity.CONFIDENTIAL)


class AgentSession(UUIDPk, Timestamps, Base):
    """A continuing conversation between one user and one agent; tasks in it share a rolling summary."""

    __tablename__ = "agent_sessions"
    __table_args__ = (Index("ix_agent_sessions_user_updated", "user_id", "updated_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)  # rolling, redacted summary of earlier tasks
    expires_at: Mapped[datetime] = mapped_column(nullable=False)


class AgentContext(UUIDPk, Base):
    """The context packet given to a task: what was included, from where, and how sensitive it was."""

    __tablename__ = "agent_contexts"

    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), unique=True, nullable=False)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_sessions.id", ondelete="SET NULL"))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)


class MemoryScope:
    USER = "USER"    # about/for one user; only retrievable in that user's tasks
    AGENT = "AGENT"  # operational knowledge of one agent, any staff initiator with that agent
    ORG = "ORG"      # organisation-wide facts entered by staff


class AgentMemory(UUIDPk, Base):
    __tablename__ = "agent_memories"
    __table_args__ = (
        CheckConstraint(check_in("scope", (MemoryScope.USER, MemoryScope.AGENT, MemoryScope.ORG)), name="scope_valid"),
        CheckConstraint(check_in("sensitivity", SENSITIVITIES), name="sensitivity_valid"),
        CheckConstraint(check_in("trust", ("HUMAN", "AGENT")), name="trust_valid"),
        CheckConstraint("scope <> 'USER' OR owner_user_id IS NOT NULL", name="user_scope_has_owner"),
        CheckConstraint("scope <> 'AGENT' OR agent_id IS NOT NULL", name="agent_scope_has_agent"),
        Index("ix_agent_memories_tsv", "tsv", postgresql_using="gin"),
        Index("ix_agent_memories_owner", "owner_user_id", "scope"),
    )

    scope: Mapped[str] = mapped_column(String(8), nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provenance: Mapped[str] = mapped_column(String(200), nullable=False)  # e.g. "agent:content task:<id>" / "staff:<id>"
    trust: Mapped[str] = mapped_column(String(8), nullable=False)
    sensitivity: Mapped[str] = mapped_column(String(16), default=Sensitivity.INTERNAL, nullable=False)
    source_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', content)", persisted=True))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)


class KnowledgeVisibility:
    PUBLIC = "PUBLIC"          # any task, including customer assistant tasks
    STAFF = "STAFF"            # tasks started by staff (admin.access)
    RESTRICTED = "RESTRICTED"  # tasks whose effective permissions include `required_permission`


class KnowledgeDocument(UUIDPk, Timestamps, Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        CheckConstraint(check_in("visibility", ("PUBLIC", "STAFF", "RESTRICTED")), name="visibility_valid"),
        CheckConstraint(check_in("sensitivity", SENSITIVITIES), name="sensitivity_valid"),
        CheckConstraint("visibility <> 'RESTRICTED' OR required_permission IS NOT NULL", name="restricted_has_permission"),
    )

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    visibility: Mapped[str] = mapped_column(String(16), default=KnowledgeVisibility.STAFF, nullable=False)
    required_permission: Mapped[str | None] = mapped_column(String(64))
    sensitivity: Mapped[str] = mapped_column(String(16), default=Sensitivity.INTERNAL, nullable=False)
    provenance: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime | None]


class KnowledgeChunk(UUIDPk, Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (UniqueConstraint("document_id", "seq"), Index("ix_knowledge_chunks_tsv", "tsv", postgresql_using="gin"))

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('english', content)", persisted=True))


class AgentMessage(UUIDPk, Base):
    """Structured, versioned agent-to-agent messages (delegation requests/results, escalations)."""

    __tablename__ = "agent_messages"
    __table_args__ = (
        CheckConstraint(check_in("kind", ("DELEGATION_REQUEST", "DELEGATION_RESULT", "ESCALATION")), name="kind_valid"),
        Index("ix_agent_messages_from_task", "from_task_id"),
    )

    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    from_task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False)
    to_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"))
    from_agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    to_agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


# ================================================================================================ schedules + events
class AgentSchedule(UUIDPk, Timestamps, Base):
    """Recurring (INTERVAL) or event-triggered (EVENT) agent work, run with the creator's live permissions."""

    __tablename__ = "agent_schedules"
    __table_args__ = (
        CheckConstraint(check_in("kind", ("INTERVAL", "EVENT")), name="kind_valid"),
        CheckConstraint("(kind = 'INTERVAL' AND interval_minutes >= 15) OR (kind = 'EVENT' AND event_type IS NOT NULL)",
                        name="kind_fields"),
        Index("ix_agent_schedules_due", "enabled", "next_run_at"),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    interval_minutes: Mapped[int | None] = mapped_column(Integer)
    event_type: Mapped[str | None] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    next_run_at: Mapped[datetime | None]
    last_run_at: Mapped[datetime | None]
    last_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL",
                                                                      use_alter=True))


class AgentEvent(UUIDPk, Base):
    """Operational alerts and notable agent events (budget warnings, failure spikes, security violations)."""

    __tablename__ = "agent_events"
    __table_args__ = (
        CheckConstraint(check_in("severity", ("INFO", "WARNING", "CRITICAL")), name="severity_valid"),
        Index("ix_agent_events_created", "created_at"),
    )

    type: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="SET NULL"))
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    acknowledged_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


# ================================================================================================ Sprint 3: research
class ResearchSource(UUIDPk, Timestamps, Base):
    __tablename__ = "research_sources"
    __table_args__ = (CheckConstraint(check_in("credibility", ("HIGH", "MEDIUM", "LOW")), name="credibility_valid"),)

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # nursing|admissions|recruitment|scholarship|exam|policy
    credibility: Mapped[str] = mapped_column(String(8), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    check_interval_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    last_checked_at: Mapped[datetime | None]
    last_hash: Mapped[str | None] = mapped_column(String(64))
    last_status: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class FindingStatus:
    NEW = "NEW"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    DRAFTED = "DRAFTED"
    PUBLISHED = "PUBLISHED"
    EXPIRED = "EXPIRED"


class ResearchFinding(UUIDPk, Timestamps, Base):
    __tablename__ = "research_findings"
    __table_args__ = (
        CheckConstraint(check_in("status", tuple(v for k, v in vars(FindingStatus).items() if not k.startswith("_"))),
                        name="status_valid"),
        CheckConstraint("credibility_score BETWEEN 0 AND 100", name="credibility_range"),
        Index("ix_research_findings_status", "status", "created_at"),
    )

    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("research_sources.id", ondelete="SET NULL"))
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(40))
    published_at: Mapped[datetime | None]
    deadline_at: Mapped[datetime | None]
    application_url: Mapped[str | None] = mapped_column(String(500))
    credibility_score: Mapped[int] = mapped_column(Integer, nullable=False)
    fraud_signals: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # duplicate detection
    status: Mapped[str] = mapped_column(String(16), default=FindingStatus.NEW, nullable=False)
    found_by_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    verified_at: Mapped[datetime | None]
    verification_note: Mapped[str | None] = mapped_column(String(500))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))


class PublishingReview(UUIDPk, Base):
    """Editorial gate between an agent-drafted post and publication. Only a human with jobs.publish decides."""

    __tablename__ = "publishing_reviews"
    __table_args__ = (
        CheckConstraint(check_in("status", ("PENDING", "APPROVED", "REJECTED")), name="status_valid"),
        Index("ix_publishing_reviews_status", "status", "created_at"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    finding_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("research_findings.id", ondelete="SET NULL"))
    requested_by_task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False)
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)  # policy validation results
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
