# Multi-agent system: requirements traceability and implementation report

Re-checked on 2026-12-10, after Sprints 2–6 and the Sprint 1 gap fixes, against the 20-section implementation prompt.

**Evidence**

| Check | Result |
|---|---|
| Backend tests | **312/312 pass**, 82 of them agent tests: `test_ai_gateway.py`, `test_agents.py`, `test_agents_platform.py`, `test_web_research.py` |
| Security evaluation (`python -m app.cli agent-eval`) | Passes with injection recall 1.0, 0% false positives, redaction 1.0, fraud recall 1.0, policy accuracy 1.0 |
| Migrations `0007` and `0008` | Upgrade, downgrade and re-upgrade verified |
| Frontend type check | Passes |

**Statuses**
- ✅ **Implemented and tested.**
- 🟡 **Implemented with a stated limitation.**
- ⚪ **Needs an external prerequisite** (keys, infrastructure) that this machine doesn't have.

## Summary

| Section | Status | Where |
|---|---|---|
| §1 Goal-oriented agents with controlled autonomy | ✅ | `app/modules/agents/` |
| §2 Existing architecture preserved | ✅ | Same stack; one module; outbox and workers reused |
| §3 Reactivity, proactivity, social ability, autonomy, context | ✅ | Below |
| §4 Orchestrator | ✅ 🟡 | `orchestrator.py`; intent routing is done by the Supervisor model |
| §5 Ten specialised agents | ✅ | `catalog.py`; 33 tools in `tools.py` and `toolkit.py` |
| §6 Context management engine | ✅ 🟡 | `context.py`; full-text retrieval because pgvector isn't installed |
| §7 Access control | ✅ 🟡 | `policy.py`; no OS-level sandbox |
| §8 AI-specific attacks | ✅ 🟡 | `guard.py`, `web/fetch.py`; one documented DNS-rebinding residual risk |
| §9 Research and publishing pipeline | ✅ ⚪ | `research.py`; web search needs a Brave key |
| §10 Tool registry | ✅ | `tools.py` |
| §11 Task engine | ✅ | `models.py`, `orchestrator.py` |
| §12 Human-in-the-loop governance | ✅ | `policy.py`, approvals, editorial reviews, kill switch |
| §13 Event-driven and proactive operation | ✅ | `handlers.py`, schedules, `run_schedules`, `monitor_sources` |
| §14 Database (20 entities) | ✅ | Migrations `0007`, `0008` |
| §15 Management APIs | ✅ | `router.py` (about 45 endpoints) |
| §16 Provider layer (OpenAI, Anthropic, Gemini, Groq) | ✅ 🟡 ⚪ | `app/integrations/ai/`; live calls need keys |
| §17 Monitoring, auditing, cost | ✅ | Metrics, alerts, usage, audit view |
| §18 Testing and evaluation | ✅ ⚪ | Tests and `evals/agents/`; the live evaluation needs keys |
| §19 Sprints 0–6 | ✅ | Below |
| §20 Engineering instructions | ✅ | |

## The six Sprint 1 gaps: all fixed

| Gap | Fix | Test |
|---|---|---|
| PLANNING state never used | A task's first run is claimed into PLANNING. The planner picks the visible tools, works out the required permissions, packs the context and stores `plan` (tools, approval needs, budgets, the model's stated approach), then moves to RUNNING | `test_planning_records_plan_permissions_and_context` |
| Required permissions and plan not stored | `agent_tasks.required_permissions` and `plan` added, and `context_id` and `session_id` too | same |
| No per-agent budget | `agents.daily_budget_usd`, checked before every model call (`AGENT_DAILY_BUDGET`) | `test_per_agent_daily_budget` |
| No tool output schema | Every tool declares an `output_model`. Output that breaks the contract is discarded and the call recorded as FAILED | `test_tool_output_contract_is_enforced` |
| No retention | Daily `agents-purge` job: conversations and tool output of tasks finished more than 90 days ago are cleared; expired memories, contexts, sessions and documents are deleted. Usage and audit are kept | `test_retention_purges_old_task_data_and_expired_memories` |
| No separate cancelled event | `agent.task.cancelled` and `agent.task.expired` events | `test_cancel_emits_cancelled_event…` |

## Detail by section

### §3 Agent characteristics ✅
- **Reactive:**
  - responds to requests and to 13 system events through EVENT schedules;
  - recovers from failures with provider fallback, retries and worker-lease recovery.
- **Proactive:**
  - INTERVAL schedules (`agents-schedules` job);
  - deterministic source monitoring every 30 minutes;
  - expiry detection and alerting.
- **Social:**
  - delegation with versioned `agent_messages` (request and result);
  - support tickets created for humans;
  - email to the task's initiator.
- **Controlled autonomy:** a bounded loop; approval for medium- and high-risk actions.
- **Contextual:**
  - sessions with rolling summaries;
  - memory;
  - knowledge;
  - role-aware tools.

### §4 Orchestrator ✅ 🟡
| Capability | Status |
|---|---|
| Decomposition, delegation, monitoring, validation, recovery, approvals | ✅ |
| Loop, cycle, depth and budget guards | ✅ |
| Context distribution | ✅ Context is packed per task at PLANNING |
| Versioned inter-agent contracts | ✅ `agent_messages.schema_version` |
| Intent classification | 🟡 The Supervisor model chooses specialists. There is no separate deterministic classifier; staff can also choose the agent directly |

### §5 Agents ✅
33 registered tools, each with a risk class, required permissions, allowed agents, input and output schemas, timeout and rate limit.

| Agent | Key tools |
|---|---|
| Supervisor | delegate, health, finance queue, violations, web search, `schedules.create` (HIGH risk, always needs approval), email and PDF report |
| Research | `web.search`, `web.fetch`, `research.record_finding` (duplicate detection, credibility, fraud signals), `research.submit_for_review` (MEDIUM) |
| Content | job drafts, research submission, catalogue statistics and content gaps |
| Educational | `education.draft_study_guide` (MEDIUM). Adds an "Original practice material… not official past examination questions" disclaimer automatically |
| Customer support | `my.orders` (requester only), `orders.lookup` (staff only), `support.create_ticket`, `support.open_requests` |
| Website quality | incomplete products, broken application links, page accessibility and SEO audit (never deploys) |
| Commerce monitoring | reconciliation cases, finance report, order lookup, work queue. **Read-only; no tool can move money** |
| Security | audit summary, agent violations (read-only) |
| Operations | health (database and Redis), outbox failures, dashboard, open support requests |
| Business intelligence | catalogue statistics, content gaps, finance report, incomplete products |

### §6 Context management ✅ 🟡
| Requirement | Implementation |
|---|---|
| Sessions | `agent_sessions`: per user and agent, with a TTL. Follow-up tasks get the rolling summary. Another user can't reuse a session (`SESSION_INVALID`) |
| Short-term working memory | Redis hash per task with a TTL (`WorkingMemory`), cleared when the task ends |
| Long-term memory | `agent_memories` with owner, scope (USER, AGENT, ORG), provenance, trust, sensitivity and expiry (90 days; 30 for confidential) |
| Permission-aware retrieval | USER memories reach only their owner's tasks; AGENT and ORG memories only staff tasks; knowledge is filtered by visibility and the task's effective permissions **before** ranking |
| Knowledge base | `knowledge_documents` and `knowledge_chunks` (automatic chunking, GIN full-text index) |
| Packing and token budget | Ranked, trimmed to `AGENT_CONTEXT_TOKEN_BUDGET` and recorded in `agent_contexts` (what was used, its source, sensitivity, token estimate). Delivered as reference data, not instructions |
| Memory poisoning | Agent-written "memories" that look like instructions are refused (`MEMORY_REJECTED`) |
| Retention | Expiry and purge jobs |
| 🟡 Semantic vectors | **pgvector is not installed on this PostgreSQL**, so retrieval uses ranked full-text search (any-term `to_tsquery` with `ts_rank`). That is the "equivalent mechanism" the spec allows. Embeddings can be added as a column on `knowledge_chunks` once pgvector and an embedding provider are available |
| 🟡 Summarisation | Session summaries are the redacted outcomes of earlier tasks, truncated to a size cap. A task whose working conversation exceeds `AGENT_CONVERSATION_TOKEN_LIMIT` stops cleanly (`CONTEXT_LIMIT`) and suggests a follow-up task in the same session; history isn't compacted by a model |

### §7 Access control ✅ 🟡
- **Six-way intersection:** user, agent, tool, ownership, task and system, enforced in code. The user's live permissions are reloaded on every call. Verified by a mutation test.
- **Agent permissions:** a normalised `agent_permissions` table. **Only the super admin can change them** (`SUPER_ADMIN_REQUIRED`).
- **Agent tools:** `agent_capabilities`, which can only include tools the registry allows for that agent (`TOOL_NOT_ALLOWED`).
- **Customers:** limited to the support agent through the intersection; staff-only tools are never even shown to the model.
- 🟡 **Sandboxing:** tools run in-process, through module services, with timeouts. There is no OS-level sandbox, because there is no code-execution or shell tool at all.
- 🟡 **Short-lived credentials:** tools receive an in-memory "effective principal" rather than credentials, so there are no tokens to expire.

### §8 AI-specific attacks ✅ 🟡
| Threat | Status |
|---|---|
| Direct and indirect injection, jailbreaks, prompt extraction | Wrapping as untrusted data, a security preamble, the evaluation corpus (20 attacks, 20 benign texts: recall 1.0, 0% false positives), audit and alert |
| Secrets, PII and exfiltration | Redaction of stored and shown outputs. Email can only go to the initiator. Report downloads are owner-only |
| SSRF and malicious pages | `Fetcher` enforces: public addresses only, checked on every redirect; http/https only; no credentials in URLs; default ports only; robots.txt; a per-domain delay; size, time and content-type caps; a blocked-domain list. 9 SSRF test cases including cloud metadata, IPv6 loopback and mixed DNS |
| Memory manipulation, cross-user leakage, tool abuse, escalation, loops, denial of wallet | Covered and tested |
| 🟡 Residual | DNS rebinding between the address check and the connection. Redirects are re-checked and responses bounded; production should route agent egress through an egress proxy |

### §9 Research and publishing ✅ ⚪
- **The pipeline:**
  1. discover (curated sources, or web search);
  2. fetch (SSRF-safe);
  3. extract (text, title, publication date, links);
  4. score credibility (0–100; .gov.ng, .edu.ng and known employer domains score highest);
  5. detect fraud signals (fees, personal email, WhatsApp, link shorteners; negation-aware);
  6. deduplicate (content hash);
  7. record the finding;
  8. run automatic publishing checks (source, https, credibility ≥ 60, no fraud, official https application link, deadline not passed);
  9. create a DRAFT post and a `publishing_reviews` entry (approval needed);
  10. a **human with `jobs.publish` approves**, which publishes through the normal content workflow;
  11. monitor sources for changes (`research.source.changed`), expire findings (`content.expired`) and check links.
- **Rules:** never publishes without a human; never invents dates or links (the system only stores what the agent recorded from the source). Tested end to end, including the duplicate and the fraudulent blog.
- ⚪ **Web search** needs `WEB_SEARCH_PROVIDER=brave` and a key. Without it, research uses the curated sources and direct page reads.

### §10–§12 Registry, task engine, governance ✅
- **Registry:** all fields in place; prohibited capabilities can't be registered.
- **Lifecycle:** all 10 states in use, with checked transitions.
- **Task fields:** plan, required permissions, context and session references, source (manual, schedule, event, delegation or assistant).
- **Governance:**
  - LOW runs automatically;
  - MEDIUM follows a configurable policy (default: approve);
  - HIGH always needs approval;
  - editorial review gates publishing;
  - emergency stop.

### §13 Events ✅
- **Emitted:**
  - `agent.task.created`, `completed`, `failed`, `cancelled`, `expired`;
  - `agent.approval.required`, `agent.security.violation`, `agent.notify.requested`;
  - `research.opportunity.discovered`, `research.source.changed`;
  - `content.verification.completed`, `content.expired`;
  - `support.ticket.created`, `system.health.degraded`;
  - **`receipt.generation_failed`** (newly emitted by the receipts module);
  - existing ones such as `payment.reconciliation_required`.
- **Consumed:** 13 event types can start EVENT schedules. Each event starts at most one task per schedule, even when delivered twice (tested).
- **Scheduled jobs:**
  - `agents-run` (3 s);
  - `agents-maintain` (recovery, expiry, alerts);
  - `agents-schedules`;
  - `agents-purge`;
  - `research-monitor`;
  - `research-expire`.
- **Schedules:** configurable by administrators (API and UI).

### §14 Database ✅
All 20 entities exist.

| Entity | Status |
|---|---|
| `agents`, `agent_capabilities`, `agent_permissions`, `agent_tasks`, `agent_task_steps`, `agent_sessions`, `agent_contexts`, `agent_memories`, `agent_messages`, `agent_tool_calls`, `agent_approvals`, `agent_schedules`, `agent_events`, `agent_usage_records`, `research_sources`, `research_findings`, `knowledge_documents`, `knowledge_chunks`, `publishing_reviews` | Tables |
| `agent_audit_logs` | A view over the append-only audit log (no duplicated audit data) |
| `agent_controls` | Extra table: the kill switch |

- **Constraints:** foreign keys, unique and check constraints, GIN full-text indexes.
- **Idempotency:** `(task_id, call_id)`, finding content hash, event-trigger deduplication, atomic task claiming.

### §15 APIs ✅
- **Agents:**
  - registration (custom agents start INACTIVE with no permissions);
  - configuration (prompt, provider, steps, daily budget);
  - capabilities;
  - permissions (super admin only);
  - activation.
- **Work:** tasks (create, list, detail with plan, context and messages, cancel); approvals; sessions.
- **Content:** memories, knowledge, research sources, findings and reviews.
- **Operations:** schedules; triggerable events; alerts (list and acknowledge); metrics; usage; providers; tools; report download.
- **Customer:** `/assistant/ask` and `/assistant/answers/{id}`.
- **Protection:** each endpoint has its own permission, with step-up MFA on changes.

### §16 Providers ✅ 🟡 ⚪
- **Providers:** Anthropic (official SDK, `claude-opus-5-5`, adaptive thinking, refusal fallbacks), OpenAI, Gemini and Groq.
- **Gateway:** fallback, circuit breakers, token and cost accounting, timeouts, retries, quotas and limits.
- 🟡 **Structured outputs:** the providers' JSON-schema modes aren't used. Tool inputs and outputs are validated by the platform instead.
- ⚪ **Live calls:** need keys in `backend/.env`.

### §17 Monitoring ✅
- **Metrics endpoint and tab:**
  - per-agent success rate, completion time and failures;
  - tool usage by decision;
  - pending approvals, flagged tasks, open alerts, research status counts, delegations.
- **Alerts:**
  - failure spike per agent (CRITICAL, emailed to agent managers);
  - 80% of the daily budget (WARNING);
  - suspected injection (WARNING).
- **Attribution:** every action carries initiator, agent and task.

### §18 Testing and evaluation ✅ ⚪
- **Tests:** 82 agent tests in total.
- **Evaluation sets:** `evals/agents/security_v1.json` with thresholds (a CI gate via `agent-eval`), and `tool_selection_v1.json`, whose live run needs `agent-eval --live` and provider keys.
- 🟡 **Not unit-tested:** the `receipt.generation_failed` emission has no dedicated test.

## What only you can complete (external prerequisites)
1. **Provider keys** (`ANTHROPIC_API_KEY` and/or `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`) and `AGENTS_ENABLED=true`. Then run `python -m app.cli agent-eval --live`.
2. **Web search (optional):** `WEB_SEARCH_PROVIDER=brave` and `BRAVE_SEARCH_API_KEY`.
3. **Semantic retrieval (optional):** install pgvector on PostgreSQL.
4. **Production hardening:** route agent web traffic through an egress proxy (closes the DNS-rebinding residual).
5. **Browser check:** the admin screens and the customer assistant type-check, but nobody has viewed them in a browser yet.
