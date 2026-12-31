# PrepZentra multi-agent system: architecture, security model and roadmap

Status: Sprints 0–6 delivered (2026-12-10). See `docs/agents-requirements-traceability.md` for the requirement-by-requirement implementation report.

## 1. What exists already (Sprint 0 inspection)

| Reusable today | Where | Used by agents for |
|---|---|---|
| Transactional outbox, idempotent handlers, scheduled jobs | `app/events/outbox.py`, `app/workers/runner.py` | Queueing and resuming agent tasks, events, schedules |
| Granular RBAC and seeding | `app/modules/identity/permissions.py`, `seed.py` | Agent service permissions; the user side of the intersection |
| Append-only audit | `app/modules/audit` | Every agent action and decision |
| Module services (catalogue, content, search, payments, administration) | `app/modules/*/service.py` | The only way tools touch data; no raw SQL is reachable from a model |
| Step-up MFA, maker-checker and the super-admin rules | `app/core/dependencies.py` | Approvals and agent administration |
| AI adapter (single `complete()` call) and quotas | `app/integrations/ai`, `app/modules/ai` | Replaced by a multi-provider gateway; the "Suggest tags" feature keeps working |

Gaps closed in Sprint 1:
- No tool calling.
- One generic HTTP provider only.
- No token or cost accounting.
- No task lifecycle.
- No way to stop all AI activity at once.

## 2. Architecture

```
Admin UI / API ──► agents.router ──► agents.service (task engine)
                                        │  outbox: agent.task.run
                                        ▼
                                  worker ──► orchestrator.run_task
                                               │ plan/act loop (bounded)
                     ┌─────────────────────────┼───────────────────────────┐
                     ▼                         ▼                           ▼
            AI gateway (providers)     policy.authorise(tool)      tools.registry → module services
            anthropic/openai/          deterministic, outside      (read-only by default; writes only
            gemini/groq + fallback,    the model; intersection     through existing services, with
            circuit breakers, usage    of 6 permission sources     approval for medium/high risk)
```

The agents module is a normal module (`app/modules/agents`) inside the monolith. It talks to other modules only through their services, it does not use microservices, and it has no new deployables.

### 2.1 Provider-independent AI gateway (`app/integrations/ai/`)

- **Neutral types:** `Message`, `ToolSpec`, `ToolCall` and `Completion` (text, tool calls, usage, stop reason). Business code never sees a provider's own request shapes.
- **Adapters:**
  - **Anthropic** uses the official `anthropic` SDK with adaptive thinking, an explicit `effort` and server-side refusal fallbacks. Thinking blocks are replayed unchanged within a run.
  - **OpenAI** uses Chat Completions over HTTP with tools.
  - **Groq** uses the same adapter, since its API is OpenAI-compatible.
  - **Gemini** uses `generateContent` with `functionDeclarations`.
  - **Memory** is a scripted adapter used in tests.
- **Gateway:**
  - The `AI_PROVIDER_ORDER` setting gives the order providers are tried in.
  - Each provider has a timeout and bounded retries, and a circuit breaker that opens after repeated failures and cools down.
  - If a provider fails before it has produced anything for a task, the gateway falls back to the next one.
  - Once a provider has answered for a task, that task stays with it, because thinking blocks only work with the model that wrote them.
  - Token and cost accounting comes from a price table in settings.

### 2.2 Task engine

- **Lifecycle:** `CREATED → PLANNING → RUNNING → VALIDATING → COMPLETED`, plus `AWAITING_APPROVAL`, `QUEUED`, `FAILED`, `CANCELLED` and `EXPIRED`. Every transition is checked against an allowed-transition table.
- **What each task records:** its objective, the initiating user, the agent, a deadline, a priority, a retry policy, a token budget, a cost budget, a maximum number of steps, the parent task (for delegation) and its depth, plus the result, error, approval and audit references.
- **Steps:** each step stores the model's sanitised summary, its tool calls (input, output, decision and duration) and the usage for that call. The task engine never stores private model reasoning; Anthropic thinking blocks are kept only in the conversation used for replay, and that is deleted when the task ends.
- **Resumption:** the conversation is stored with the task (JSONB), so a task paused for approval resumes exactly where it stopped.

### 2.3 Deterministic permission policy (`policy.py`)

A tool call runs only if **every** check passes. The model never decides access.

1. The requesting user's **current** permissions, reloaded from the database before each call. A suspended user, or a revoked role, stops the task.
2. The agent's service permissions (the `agents.permissions` column).
3. The tool's required permissions.
4. The tool's `allowed_agents` list.
5. Task restrictions: the task's own tool allow-list, if one is set.
6. System policy:
   - the agent kill switch;
   - the agent is active;
   - the risk class (PROHIBITED tools cannot be registered; HIGH always needs approval; MEDIUM follows `AGENT_MEDIUM_RISK_POLICY`);
   - per-tool rate limits;
   - budgets.

Tools receive an `EffectivePrincipal`, whose `has(permission)` answers only for the intersection. Existing services that check `principal.has(...)` therefore narrow automatically.

### 2.4 Human-in-the-loop

- **LOW risk:** runs automatically, e.g. search, read-only summaries, drafting into memory.
- **MEDIUM risk:** needs an approval unless the policy is set to `auto`, e.g. creating draft job posts. The default policy is `approve`.
- **HIGH risk:** always needs an approval. Approving requires the `agents.approve` permission and a step-up MFA check. The approver must be someone other than the task's initiator, except the super admin (owner decision, 2026-12-09).
- **PROHIBITED:** can never be registered as a tool. This covers arbitrary SQL or shell, granting privileges, disabling controls, reading credentials and deploying.
- **Kill switch:** `agent_controls.enabled` is checked before every model call and every tool call. Turning it off cancels nothing silently; running tasks stop at the next check and are marked `CANCELLED` with the reason "kill switch".

## 3. AI-specific threat model (STRIDE-style, condensed)

| Threat | Control (deterministic first) | Detection (supplementary) |
|---|---|---|
| Direct or indirect prompt injection | Tools are authorised by policy, not by the model. Tool output is wrapped as untrusted data with a fixed notice. System prompts state that data is never instructions. | Pattern detector on objectives and tool output. Hits are audited and raise `agent.security.violation`, and the content is quarantined in the stored step. |
| Privilege escalation through tools | Six-way intersection; `EffectivePrincipal`; no role or permission tools exist. | Denied calls are audited with their reason. |
| Unauthorised delegation, loops, recursion | Maximum delegation depth; an agent cannot be delegated to if it is already in the task's ancestry (cycle check); maximum steps; maximum tool calls per step; deadline. | Every limit hit is recorded as a task failure reason. |
| Denial of wallet or excessive tokens | Per-task token and cost budgets, a daily cost ceiling across all agents, per-tool rate limits, the provider quota, `max_tokens` per call. | Usage records; the dashboard. |
| Secret or system-prompt disclosure | The model never receives credentials; outputs are redacted (API keys, bearer tokens, private keys, emails beyond the user's own) before storage or display. | Redactions are counted and audited. |
| Cross-user leakage | Tasks are owned by their initiator, and listing is filtered unless the caller has `agents.read`. Tool data comes only through permission-checked services. | Sprint 2: context records carry owner, scope and sensitivity. |
| Context poisoning / memory manipulation | Sprint 1 has no long-term memory; the conversation is per task and discarded at the end. | Sprint 2: memory writes need provenance and may not raise trust. |
| Server-side request forgery (Sprint 3 web research) | Fetches will go through an egress allow-list with no private or loopback ranges, enforced after DNS resolution, with size and time caps. | Fetch logs. |
| Provider outage | Circuit breakers, fallback order, bounded retries, graceful task failure. | Breaker state is visible through the API. |

## 4. Agents (registry seeded in Sprint 1)

Each agent has:
- a service identity (`agents` row);
- an explicit permission set;
- an allowed tool list;
- a system prompt;
- a model preference.

Agents ship **inactive** except the supervisor, operations, commerce-monitor and business-intelligence agents, which have read-only tools in Sprint 1. The others are activated as their tools arrive in later sprints.

## 5. Roadmap and acceptance criteria

| Sprint | Scope | Acceptance (automated tests unless noted) |
|---|---|---|
| 0 ✅ | This document, ADR-0012, permissions, threat model | Reviewed by the owner |
| 1 ✅ | Gateway with 4 providers plus fallback; tool registry; policy; task engine; orchestrator with delegation; approvals; kill switch; budgets; usage; admin APIs and UI | Provider adapters parse tool calls; fallback and breaker; intersection denies; approval pauses and resumes; cancel; maximum steps; budget; delegation depth and cycle; kill switch; injection is flagged and cannot escalate; secrets redacted |
| 2 ✅ | Context engine: sessions, working memory (Redis), long-term memory (PostgreSQL), full-text knowledge base (pgvector-ready; pgvector not installed here), permission-aware retrieval, retention jobs | No cross-user retrieval; expiry purges; token budget packing |
| 3 ✅ | Research and publishing: egress-controlled fetch, robots.txt, source credibility, cross-checks, draft → editorial review → publish, expiry monitoring | Never publishes without a source and date; SSRF tests; duplicate detection |
| 4 ✅ | Educational, support, commerce and business-intelligence agents, with their tools | Support sees only the requesting user's orders; finance agent is read-only (cannot mutate) |
| 5 ✅ | Security, operations and website-quality agents (link checker, accessibility scan) | Read-only; findings become proposals, never deployments |
| 6 ✅ | Adversarial evaluation set, cost tuning, runbooks | The evaluation set passes the agreed thresholds; an injection corpus is blocked |

## Examination question agents

Eight agents write and check practice questions for JAMB, WAEC and NECO. They run in a background pipeline rather than as free agent tasks, and share this platform's kill switch, usage records and daily limit. See the [phase 3 record](examination-engine/phase3-ai-questions.md).
