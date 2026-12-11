"use client";

import { AlertTriangle, ArrowLeft, Bot, Check, CircleStop, Cpu, FileDown, Play, Plus, ShieldAlert, Sparkles, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { AgentText } from "@/components/shared/agent-text";
import { ChatInput } from "@/components/shared/chat-input";
import { useAgentStream } from "@/lib/use-agent-stream";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert, Badge, Card } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { AgentApproval, AgentInfo, AgentTask, AgentTaskDetail } from "@/lib/api/types";
import { formatDateTime } from "@/lib/utils";
import * as api from "../api";
import {
  AdminHeader, DataTable, DeleteButton, FilterSelect, FormDialog, JsonBlock, KeyValues, Mono, Pager, StatusPill, Toolbar,
  useAction, useDialog, useList, useLoad,
} from "../components/kit";
import { ConfigureAgentDialog, KnowledgePanel, MonitoringPanel, ResearchPanel, SchedulesPanel } from "./agents-platform";

/** What each agent is for, as one-click starting points (staff can edit before starting). */
export const SUGGESTED_TASKS: Record<string, string[]> = {
  supervisor: ["Give me a full status report: operations, finance queues and anything that needs a human today.",
               "Find content gaps in our catalogue and ask the research agent to look for matching announcements."],
  operations: ["Summarise today's operational issues and what needs attention first.",
               "Check failed background events and e-mail me a short incident summary."],
  "commerce-monitor": ["List open reconciliation cases and recommend which finance workflow to use for each.",
                       "Prepare a 30-day revenue and refunds summary as a PDF report."],
  "business-intel": ["Which exam categories have no published materials, and which employers are recruiting without prep packs?",
                     "Recommend three new products based on catalogue gaps, with the evidence for each."],
  content: ["Draft recruitment updates from verified research findings that are not yet drafted.",
            "Check for duplicate job posts about the same recruitment and list them."],
  research: ["Check official nursing school and JAMB sources for new admission or registration announcements and record verified findings.",
             "Look for new graduate trainee recruitment announcements from official employer sites and record them with sources."],
  support: ["Summarise open support requests by category and suggest replies for the most common ones.",
            "Look up order {reference} and explain its payment and download status."],
  education: ["Write an original 20-question practice set with worked answers for School of Nursing English, as a draft study guide.",
              "Create a 4-week study plan for the JAMB Use of English exam using our materials."],
  quality: ["Audit the homepage for accessibility and SEO issues and list fixes by priority.",
            "Find published materials with missing information and broken job application links."],
  security: ["Review the last 24 hours of failed sign-ins, denied actions and agent violations; recommend remediation.",
             "Check for suspected prompt-injection attempts against agents this week."],
};

const PROVIDER_NAMES: Record<string, string> = { anthropic: "Anthropic", openai: "OpenAI", gemini: "Google Gemini", groq: "Groq" };
const providerName = (p: string) => PROVIDER_NAMES[p] ?? p;

const ACTIVE_STATES = new Set(["CREATED", "QUEUED", "PLANNING", "RUNNING", "VALIDATING"]);
const TASK_STATUSES = ["QUEUED", "RUNNING", "AWAITING_APPROVAL", "COMPLETED", "FAILED", "CANCELLED", "EXPIRED"];
const usd = (n: number) => `$${n.toFixed(n < 1 ? 4 : 2)}`;
const RISK_TONE = { LOW: "success", MEDIUM: "warning", HIGH: "danger" } as const;

/** Re-run `reload` every `ms` while `active` is true (live task progress without a socket). */
function usePoll(active: boolean, reload: () => void, ms = 3000) {
  React.useEffect(() => {
    if (!active) return;
    const t = window.setInterval(reload, ms);
    return () => window.clearInterval(t);
  }, [active, reload, ms]);
}

// ================================================================================================ overview page
export function AgentsSection() {
  const { can } = useSession();
  const control = useLoad(() => (can("agents.read") ? api.agentControl() : Promise.resolve(null)), []);
  const providers = useLoad(() => (can("agents.read") ? api.agentProviders() : Promise.resolve(null)), []);
  const agents = useLoad(() => api.listAgents(), []);
  const approvals = useLoad(() => (can("agents.approve") ? api.listAgentApprovals({ status: "PENDING", page_size: 1 }) : Promise.resolve(null)), []);
  const create = useDialog<{ agent?: string; objective?: string }>();
  const register = useDialog();
  const stop = useDialog();
  const sessions = useLoad(() => (can("agents.run") ? api.agentSessions().catch(() => null) : Promise.resolve(null)), []);
  const { exec } = useAction();
  const [tab, setTab] = React.useState("tasks");
  const [refreshKey, setRefreshKey] = React.useState(0);

  const ctl = control.data;
  const off = ctl ? !ctl.deployment_enabled || !ctl.enabled : false;
  const activeAgents = (agents.data ?? []).filter((a) => a.status === "ACTIVE");
  const pendingCount = approvals.data?.total ?? 0;

  return (
    <>
      <AdminHeader
        title="AI agents"
        description="Goal-driven assistants that work through PrepZentra's own services, under your permissions and approvals."
        actions={
          <>
            {can("agents.manage") && ctl?.enabled ? (
              <Button variant="destructive" size="sm" onClick={() => stop.open(true)}><CircleStop /> Emergency stop</Button>
            ) : null}
            {can("agents.manage") ? <Button variant="outline" size="sm" onClick={() => register.open(true)}><Bot /> Register agent</Button> : null}
            {can("agents.run") ? <Button onClick={() => create.open({})} disabled={off}><Plus /> New task</Button> : null}
          </>
        }
      />

      {ctl && !ctl.deployment_enabled ? (
        <Alert tone="warning" icon={<AlertTriangle aria-hidden />} title="Agents are switched off for this deployment" className="mb-5">
          Set <Mono>AGENTS_ENABLED=true</Mono> in the backend environment and add at least one provider key
          (<Mono>ANTHROPIC_API_KEY</Mono>, <Mono>OPENAI_API_KEY</Mono>, <Mono>GEMINI_API_KEY</Mono> or <Mono>GROQ_API_KEY</Mono>), then restart the API and worker.
        </Alert>
      ) : null}
      {ctl && ctl.deployment_enabled && !ctl.enabled ? (
        <Alert tone="danger" icon={<ShieldAlert aria-hidden />} title="Emergency stop is on — no agent can run" className="mb-5">
          {ctl.reason ? <p>Reason: {ctl.reason}</p> : null}
          {can("agents.manage") ? (
            <Button size="sm" className="mt-3" onClick={async () => { if (await exec("resume", () => api.setAgentControl(true), "Agents resumed.")) control.reload(); }}>
              <Play /> Resume agents
            </Button>
          ) : null}
        </Alert>
      ) : null}

      {providers.data ? <ProviderStrip data={providers.data} /> : null}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="tasks">Tasks</TabsTrigger>
          {can("agents.approve") ? (
            <TabsTrigger value="approvals">
              Approvals{pendingCount ? <span className="ml-2 rounded-full bg-sun-400 px-2 py-0.5 text-xs font-bold text-navy-950">{pendingCount}</span> : null}
            </TabsTrigger>
          ) : null}
          <TabsTrigger value="agents">Agents</TabsTrigger>
          {can("jobs.create") ? <TabsTrigger value="research">Research</TabsTrigger> : null}
          {can("agents.read") ? <TabsTrigger value="knowledge">Knowledge & memory</TabsTrigger> : null}
          {can("agents.read") ? <TabsTrigger value="schedules">Schedules</TabsTrigger> : null}
          {can("agents.read") ? <TabsTrigger value="monitoring">Monitoring</TabsTrigger> : null}
          {can("agents.read") ? <TabsTrigger value="usage">Usage & cost</TabsTrigger> : null}
          <TabsTrigger value="tools">Tools</TabsTrigger>
        </TabsList>
        <TabsContent value="tasks" className="mt-6"><TasksPanel agents={agents.data ?? []} refreshKey={refreshKey} /></TabsContent>
        {can("agents.approve") ? <TabsContent value="approvals" className="mt-6"><ApprovalsPanel onDecided={approvals.reload} /></TabsContent> : null}
        <TabsContent value="agents" className="mt-6">
          <AgentsPanel agents={agents.data} onChanged={agents.reload} canStart={can("agents.run") && !off}
            onStart={(slug) => create.open({ agent: slug, objective: SUGGESTED_TASKS[slug]?.[0] })} />
        </TabsContent>
        {can("jobs.create") ? <TabsContent value="research" className="mt-6"><ResearchPanel /></TabsContent> : null}
        {can("agents.read") ? <TabsContent value="knowledge" className="mt-6"><KnowledgePanel /></TabsContent> : null}
        {can("agents.read") ? <TabsContent value="schedules" className="mt-6"><SchedulesPanel agents={agents.data ?? []} /></TabsContent> : null}
        {can("agents.read") ? <TabsContent value="monitoring" className="mt-6"><MonitoringPanel /></TabsContent> : null}
        {can("agents.read") ? <TabsContent value="usage" className="mt-6"><UsagePanel /></TabsContent> : null}
        <TabsContent value="tools" className="mt-6"><ToolsPanel /></TabsContent>
      </Tabs>

      <FormDialog
        key={JSON.stringify(create.target)}
        {...create.props}
        title="New agent task"
        description="Describe the outcome you want. The agent can only use its own tools, within your permissions."
        fields={[
          { name: "agent", label: "Agent", type: "select", required: true,
            options: activeAgents.map((a) => ({ value: a.slug, label: `${a.name} — ${a.description}` })),
            defaultValue: create.target?.agent ?? activeAgents.find((a) => a.slug === "supervisor")?.slug ?? activeAgents[0]?.slug },
          { name: "objective", label: "Objective", type: "textarea", required: true, minLength: 5, maxLength: 4000,
            defaultValue: create.target?.objective,
            hint: `Suggestions: ${(SUGGESTED_TASKS[create.target?.agent ?? "supervisor"] ?? []).map((t) => `“${t}”`).join("  ")}` },
          { name: "session_id", label: "Conversation", type: "select",
            hint: "Continue an earlier conversation with the same agent so it remembers what was discussed.",
            options: [{ value: "", label: "Start a new conversation" },
              ...(sessions.data?.items ?? []).map((x) => ({ value: x.id, label: `${(agents.data ?? []).find((a) => a.id === x.agent_id)?.name ?? "Agent"} — ${x.title}` }))] },
        ]}
        submitLabel="Start task"
        onSubmit={async (v) => {
          const t = await exec("create", () => api.createAgentTask({ agent: String(v.agent), objective: String(v.objective), session_id: v.session_id ? String(v.session_id) : null }), "Task started.");
          if (!t) return false;
          setRefreshKey((k) => k + 1);
          window.location.assign(`/admin/agents/tasks/${t.id}`);
          return true;
        }}
      />
      <RegisterAgentDialog {...register.props} onDone={agents.reload} />
      <FormDialog
        {...stop.props}
        title="Emergency stop"
        description="Stops every running and queued agent task immediately and blocks new ones until you resume."
        fields={[{ name: "reason", label: "Reason", required: true, minLength: 3, maxLength: 300 }]}
        submitLabel="Stop all agents"
        onSubmit={async (v) => {
          const r = await exec("stop", () => api.setAgentControl(false, String(v.reason)), "All agents stopped.");
          if (r) { control.reload(); setRefreshKey((k) => k + 1); }
          return !!r;
        }}
      />
    </>
  );
}

function ProviderStrip({ data }: { data: NonNullable<Awaited<ReturnType<typeof api.agentProviders>>> }) {
  if (!data.providers.length)
    return (
      <Alert tone="warning" icon={<Cpu aria-hidden />} title="No AI provider configured" className="mb-5">
        Add a key for Anthropic, OpenAI, Gemini or Groq to the backend environment. Providers are tried in this order: {data.order.join(" → ")}.
      </Alert>
    );
  return (
    <div className="mb-5 flex flex-wrap items-center gap-2 text-sm">
      <span className="flex items-center gap-1.5 font-medium text-slate-600"><Cpu className="size-4" aria-hidden /> Providers (fallback order):</span>
      {data.providers.map((p) => (
        <span key={p.provider} className="inline-flex items-center gap-2 rounded-full border border-border bg-white px-3 py-1">
          <span className={`size-2 rounded-full ${p.circuit === "closed" ? "bg-emerald-600" : p.circuit === "half-open" ? "bg-sun-500" : "bg-red-600"}`} aria-hidden />
          <span className="font-semibold text-navy-950">{providerName(p.provider)}</span>
          <span className="text-slate-500">{p.model}</span>
          <span className="sr-only">circuit {p.circuit}</span>
        </span>
      ))}
    </div>
  );
}

function TasksPanel({ agents, refreshKey }: { agents: AgentInfo[]; refreshKey: number }) {
  const list = useList((q) => api.listAgentTasks(q), { status: "" });
  const names = Object.fromEntries(agents.map((a) => [a.id, a.name]));
  const running = (list.data?.items ?? []).some((t) => ACTIVE_STATES.has(t.status));
  usePoll(running, list.reload);
  React.useEffect(() => { if (refreshKey) list.reload(); }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={TASK_STATUSES} />
      </Toolbar>
      <DataTable
        caption="Agent tasks"
        rows={list.data?.items}
        loading={list.loading && !list.data}
        error={list.error}
        onRetry={list.reload}
        empty="No agent tasks yet. Start one with “New task”."
        columns={[
          { header: "Objective", cell: (t) => (
            <Link href={`/admin/agents/tasks/${t.id}`} className="line-clamp-2 max-w-md font-medium text-navy-950 underline-offset-4 hover:underline">
              {t.flagged ? <ShieldAlert className="mr-1 inline size-4 text-sun-700" aria-label="Flagged" /> : null}{t.objective}
            </Link>
          ) },
          { header: "Agent", cell: (t) => names[t.agent_id] ?? "—" },
          { header: "Status", cell: (t) => <StatusPill status={t.status} /> },
          { header: "Steps", align: "right", cell: (t) => <span className="tabular-nums">{t.steps_used}/{t.max_steps}</span> },
          { header: "Cost", align: "right", cell: (t) => <span className="tabular-nums">{usd(t.cost_used_usd)}</span> },
          { header: "Started", cell: (t) => formatDateTime(t.created_at) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

function ApprovalsPanel({ onDecided }: { onDecided: () => void }) {
  const list = useList((q) => api.listAgentApprovals(q), { status: "PENDING" });
  return (
    <>
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["PENDING", "APPROVED", "REJECTED", "EXPIRED"]} />
      </Toolbar>
      {list.data && !list.data.items.length ? (
        <Card className="p-8 text-center text-slate-600">Nothing waiting for a decision.</Card>
      ) : (
        <ul className="grid auto-rows-fr gap-4 lg:grid-cols-2">
          {(list.data?.items ?? []).map((a) => (
            <li key={a.id} className="flex"><ApprovalCard approval={a} onDecided={() => { list.reload(); onDecided(); }} /></li>
          ))}
        </ul>
      )}
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

function ApprovalCard({ approval: a, onDecided }: { approval: AgentApproval; onDecided: () => void }) {
  const { exec, busy } = useAction();
  const reject = useDialog();
  return (
    <Card className="flex w-full flex-col p-5">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={RISK_TONE[a.risk as keyof typeof RISK_TONE] ?? "neutral"}>{a.risk} risk</Badge>
        <Mono>{a.tool}</Mono>
        <span className="ml-auto"><StatusPill status={a.status} /></span>
      </div>
      <p className="mt-2 text-xs text-slate-500">Requested {formatDateTime(a.requested_at)} · <Link className="underline underline-offset-2" href={`/admin/agents/tasks/${a.task_id}`}>open task</Link></p>
      <div className="mt-3 flex-1"><JsonBlock value={a.arguments} /></div>
      {a.note ? <p className="mt-2 text-sm text-slate-700">Note: {a.note}</p> : null}
      {a.status === "PENDING" ? (
        <div className="mt-4 flex gap-2">
          <Button size="sm" loading={busy === "approve"} onClick={async () => { if (await exec("approve", () => api.decideAgentApproval(a.id, "APPROVE"), "Approved — the agent will continue.")) onDecided(); }}><Check /> Approve</Button>
          <Button size="sm" variant="outline" onClick={() => reject.open(true)}><X /> Reject</Button>
        </div>
      ) : null}
      <FormDialog
        {...reject.props}
        title="Reject this action"
        description="The agent is told it was rejected (with your note) and continues without it."
        fields={[{ name: "note", label: "Note for the agent", type: "textarea", maxLength: 500 }]}
        submitLabel="Reject"
        onSubmit={async (v) => {
          const r = await exec("reject", () => api.decideAgentApproval(a.id, "REJECT", String(v.note || "")), "Rejected.");
          if (r) onDecided();
          return !!r;
        }}
      />
    </Card>
  );
}

function AgentsPanel({ agents, onChanged, onStart, canStart }: { agents: AgentInfo[] | null; onChanged: () => void; onStart: (slug: string) => void; canStart: boolean }) {
  const { can } = useSession();
  const { exec, busy } = useAction();
  const [configuring, setConfiguring] = React.useState<string | null>(null);
  if (!agents) return <p className="text-sm text-slate-600">Loading…</p>;
  return (
    <ul className="grid auto-rows-fr gap-4 md:grid-cols-2 xl:grid-cols-3">
      {agents.map((a) => (
        <li key={a.id} className="flex">
          <Card className="flex w-full flex-col p-5">
            <div className="flex items-start gap-3">
              <span className={`flex size-10 shrink-0 items-center justify-center rounded-lg ${a.status === "ACTIVE" ? "bg-navy-900 text-sun-300" : "bg-slate-100 text-slate-400"}`}>
                <Bot className="size-5" aria-hidden />
              </span>
              <div className="min-w-0 flex-1">
                <h3 className="font-semibold text-navy-950">{a.name}</h3>
                <StatusPill status={a.status} />
              </div>
            </div>
            <p className="mt-3 line-clamp-3 min-h-[3lh] text-sm text-slate-600">{a.description}</p>
            <div className="mt-3 flex min-h-7 flex-wrap gap-1.5">
              {a.allowed_tools.length ? a.allowed_tools.map((t) => <Badge key={t} tone="navy">{t}</Badge>) : <span className="text-xs text-slate-500">Tools arrive in a later release</span>}
            </div>
            <p className="mt-2 text-xs text-slate-500">
              Service permissions: {a.permissions.length ? a.permissions.join(", ") : "none (public data only)"}
            </p>
            {(can("agents.manage") || (canStart && a.status === "ACTIVE")) ? (
              <div className="mt-auto flex flex-wrap gap-2 pt-4">
                {canStart && a.status === "ACTIVE" ? <Button size="sm" onClick={() => onStart(a.slug)}><Play /> Start task</Button> : null}
                {can("agents.manage") ? <Button size="sm" variant={a.status === "ACTIVE" ? "outline" : "primary"} loading={busy === a.slug}
                  onClick={async () => { if (await exec(a.slug, () => api.setAgentStatus(a.slug, a.status === "ACTIVE" ? "INACTIVE" : "ACTIVE"), a.status === "ACTIVE" ? "Agent paused." : "Agent activated.")) onChanged(); }}>
                  {a.status === "ACTIVE" ? "Pause agent" : "Activate agent"}
                </Button> : null}
                {can("agents.manage") ? <Button size="sm" variant="ghost" onClick={() => setConfiguring(a.slug)}>Configure</Button> : null}
                {can("agents.manage") && a.is_builtin === false ? (
                  <DeleteButton what="agent" name={a.name} onDelete={() => api.deleteAgent(a.slug)} onDone={onChanged}
                    note="Only custom agents that have never run can be deleted. An agent with task history is kept for the audit trail: pause it instead." />
                ) : null}
              </div>
            ) : null}
          </Card>
        </li>
      ))}
      <ConfigureAgentDialog slug={configuring} open={!!configuring} onOpenChange={(o) => !o && setConfiguring(null)}
        onSaved={() => { setConfiguring(null); onChanged(); }} />
    </ul>
  );
}

function UsagePanel() {
  const [days, setDays] = React.useState("7");
  const usage = useLoad(() => api.agentUsage(Number(days)), [days]);
  const u = usage.data;
  if (!u) return <p className="text-sm text-slate-600">Loading…</p>;
  const pct = u.daily_limit_usd ? Math.min(100, (u.today_cost_usd / u.daily_limit_usd) * 100) : 0;
  return (
    <div className="space-y-6">
      <Toolbar><FilterSelect label="Period" value={days} onChange={setDays} options={[{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }]} /></Toolbar>
      <div className="grid auto-rows-fr gap-4 sm:grid-cols-3">
        <Card className="p-5">
          <p className="text-sm text-slate-600">Spent today</p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-navy-950">{usd(u.today_cost_usd)}</p>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-slate-100" role="meter" aria-valuemin={0} aria-valuemax={u.daily_limit_usd} aria-valuenow={u.today_cost_usd} aria-label="Daily spend against limit">
            <div className={`h-full rounded-full ${pct >= 90 ? "bg-red-600" : pct >= 70 ? "bg-sun-500" : "bg-emerald-600"}`} style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-1.5 text-xs text-slate-500">Daily limit {usd(u.daily_limit_usd)} — agents stop when it is reached</p>
        </Card>
        <Card className="p-5">
          <p className="text-sm text-slate-600">Model calls ({u.days} d)</p>
          <p className="mt-1 text-2xl font-bold tabular-nums text-navy-950">{u.by_model.reduce((n, m) => n + m.calls, 0)}</p>
        </Card>
        <Card className="p-5">
          <p className="text-sm text-slate-600">Tasks ({u.days} d)</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {Object.entries(u.tasks_by_status).length ? Object.entries(u.tasks_by_status).map(([s, n]) => (
              <span key={s} className="inline-flex items-center gap-1"><StatusPill status={s} /><span className="text-sm tabular-nums">{n}</span></span>
            )) : <span className="text-sm text-slate-500">None</span>}
          </div>
        </Card>
      </div>
      <DataTable
        caption="Usage by model"
        rows={u.by_model.map((m) => ({ ...m, id: `${m.provider}/${m.model}` }))}
        empty="No model calls in this period."
        columns={[
          { header: "Provider", cell: (m) => <span className="capitalize">{m.provider}</span> },
          { header: "Model", cell: (m) => <Mono>{m.model}</Mono> },
          { header: "Calls", align: "right", cell: (m) => m.calls },
          { header: "Input tokens", align: "right", cell: (m) => m.input_tokens.toLocaleString() },
          { header: "Output tokens", align: "right", cell: (m) => m.output_tokens.toLocaleString() },
          { header: "Cost", align: "right", cell: (m) => usd(m.cost_usd) },
        ]}
      />
    </div>
  );
}

function ToolsPanel() {
  const tools = useLoad(() => api.agentTools(), []);
  return (
    <DataTable
      caption="Tool registry"
      rows={tools.data?.map((t) => ({ ...t, id: t.name }))}
      loading={tools.loading}
      error={tools.error}
      columns={[
        { header: "Tool", cell: (t) => <Mono>{t.name}</Mono> },
        { header: "What it does", cell: (t) => <span className="line-clamp-2 max-w-md">{t.description}</span> },
        { header: "Risk", cell: (t) => <Badge tone={RISK_TONE[t.risk]}>{t.risk}</Badge> },
        { header: "Approval", cell: (t) => (t.approval ? "Human approval" : "Automatic") },
        { header: "Needs", cell: (t) => t.required_permissions.join(", ") || "—" },
      ]}
    />
  );
}

// ================================================================================================ task detail
export function AgentTaskSection({ id }: { id: string }) {
  const { can, user } = useSession();
  const detail = useLoad(() => api.agentTask(id), [id]);
  const { exec, busy } = useAction();
  const d: AgentTaskDetail | null = detail.data;
  usePoll(!!d && (ACTIVE_STATES.has(d.task.status) || d.task.status === "AWAITING_APPROVAL"), detail.reload);

  if (detail.loading && !d) return <p className="text-sm text-slate-600">Loading…</p>;
  if (!d) return <Alert tone="danger">Couldn't load this task.</Alert>;
  const t = d.task;
  const live = ACTIVE_STATES.has(t.status) || t.status === "AWAITING_APPROVAL";
  const canCancel = live && (t.initiated_by === user?.id || can("agents.manage"));

  return (
    <>
      <Link href="/admin/agents" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-600 hover:text-navy-950"><ArrowLeft className="size-4" aria-hidden /> All agent tasks</Link>
      <AdminHeader
        title={t.objective.length > 90 ? `${t.objective.slice(0, 90)}…` : t.objective}
        description={`${d.agent_slug ?? "agent"} · started ${formatDateTime(t.created_at)}`}
        actions={
          <>
            <StatusPill status={t.status} />
            {canCancel ? <Button size="sm" variant="outline" loading={busy === "cancel"} onClick={async () => { if (await exec("cancel", () => api.cancelAgentTask(t.id), "Task cancelled.")) detail.reload(); }}><X /> Cancel</Button> : null}
          </>
        }
      />
      {t.flagged ? (
        <Alert tone="warning" icon={<ShieldAlert aria-hidden />} title="Possible prompt injection detected" className="mb-5">
          Content in this task looked like an attempt to change the agent's instructions. It was treated as data only; review the flagged tool output below.
        </Alert>
      ) : null}
      {t.status === "AWAITING_APPROVAL" ? (
        <Alert tone="info" icon={<Sparkles aria-hidden />} title="Waiting for a human decision" className="mb-5">
          An action needs approval before the agent can continue.
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="space-y-6">
          {ACTIVE_STATES.has(t.status) && !t.result ? <LiveResponse taskId={t.id} onDone={detail.reload} /> : t.result ? (
            <Card className="p-5">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Result</h2>
              <AgentText text={t.result} className="mt-3" />
            </Card>
          ) : t.error_message ? (
            <Alert tone={t.status === "FAILED" ? "danger" : "warning"} title={t.status === "FAILED" ? "The task failed" : `Task ${t.status.toLowerCase()}`}>
              {t.error_message} {t.error_code ? <Mono className="ml-1">({t.error_code})</Mono> : null}
            </Alert>
          ) : null}

          {d.approvals.filter((a) => a.status === "PENDING").length && can("agents.approve") ? (
            <div className="grid auto-rows-fr gap-4 md:grid-cols-2">
              {d.approvals.filter((a) => a.status === "PENDING").map((a) => <div key={a.id} className="flex"><ApprovalCard approval={a} onDecided={detail.reload} /></div>)}
            </div>
          ) : null}

          <Card className="p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Activity</h2>
            {d.steps.length || d.tool_calls.length ? (
              <ol className="mt-4 space-y-4 border-l-2 border-slate-200 pl-5">
                {d.steps.map((s) => (
                  <li key={s.seq} className="relative">
                    <span className="absolute -left-[1.72rem] top-1 size-3 rounded-full border-2 border-white bg-navy-900 ring-1 ring-navy-200" aria-hidden />
                    <p className="text-xs text-slate-500">Step {s.seq} · <span>{providerName(s.provider)}</span> <Mono>{s.model}</Mono> · {s.input_tokens + s.output_tokens} tokens · {usd(s.cost_usd)}</p>
                    {s.summary ? <AgentText text={s.summary} size="sm" className="mt-1" /> : null}
                    <ul className="mt-2 space-y-2">
                      {d.tool_calls.filter((c) => d.steps.length && c.created_at >= s.created_at && (d.steps.find((x) => x.seq === s.seq + 1)?.created_at ?? "9") > c.created_at).map((c) => (
                        <ToolCallRow key={c.id} call={c} />
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="mt-3 text-sm text-slate-600">{live ? "Waiting for the first step…" : "No activity recorded."}</p>
            )}
          </Card>

          <Reports detail={d} />
          {d.messages.length ? (
            <Card className="p-5">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Agent-to-agent messages</h2>
              <ul className="mt-3 space-y-2 text-sm">
                {d.messages.map((m) => (
                  <li key={m.id} className="rounded-md border border-border p-3">
                    <p className="flex items-center gap-2 text-xs text-slate-500"><Badge tone="navy">{m.kind.replace(/_/g, " ").toLowerCase()}</Badge> v{m.schema_version} · {formatDateTime(m.created_at)}</p>
                    <p className="mt-1 line-clamp-4 whitespace-pre-wrap text-navy-950">{String(m.payload.objective ?? m.payload.result ?? m.payload.status ?? "")}</p>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
          {!live && t.session_id && t.initiated_by === user?.id && d.agent_slug && can("agents.run") ? (
            <FollowUp agent={d.agent_slug} sessionId={t.session_id} />
          ) : null}
          {d.children.length ? (
            <Card className="p-5">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Delegated sub-tasks</h2>
              <ul className="mt-3 space-y-2">
                {d.children.map((c: AgentTask) => (
                  <li key={c.id} className="flex items-center justify-between gap-3 rounded-md border border-border p-3">
                    <Link href={`/admin/agents/tasks/${c.id}`} className="line-clamp-1 text-sm font-medium text-navy-950 underline-offset-4 hover:underline">{c.objective}</Link>
                    <StatusPill status={c.status} />
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>

        <div className="h-fit space-y-6">
        <Card className="p-5">
          <KeyValues items={[
            ["Agent", d.agent_slug],
            ["Provider", t.provider ? providerName(t.provider) : "—"],
            ["Steps", `${t.steps_used} of ${t.max_steps}`],
            ["Tokens", `${t.tokens_used.toLocaleString()} of ${t.token_budget.toLocaleString()}`],
            ["Cost", `${usd(t.cost_used_usd)} of ${usd(t.cost_budget_usd)}`],
            ["Deadline", formatDateTime(t.deadline_at)],
            ["Finished", t.finished_at ? formatDateTime(t.finished_at) : "—"],
            ["Attempts", t.attempts],
            ["Source", t.source],
          ]} />
        </Card>
        {t.plan ? (
          <Card className="p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Plan</h2>
            {t.plan.approach ? <AgentText text={String(t.plan.approach)} size="sm" className="mt-2" /> : null}
            <p className="mt-3 text-xs text-slate-500">Tools available</p>
            <div className="mt-1 flex flex-wrap gap-1">{(t.plan.tools as string[] ?? []).map((n) => <Badge key={n} tone="navy">{n}</Badge>)}</div>
            {t.required_permissions?.length ? <p className="mt-3 text-xs text-slate-500">Permissions used: {t.required_permissions.join(", ")}</p> : null}
          </Card>
        ) : null}
        {d.context?.items.length ? (
          <Card className="p-5">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Context given</h2>
            <ul className="mt-2 space-y-1.5 text-xs text-slate-700">
              {d.context.items.map((i, n) => <li key={n}><Badge tone="neutral">{i.kind.replace("_", " ")}</Badge> {i.provenance} · {i.sensitivity.toLowerCase()} · ~{i.tokens} tokens</li>)}
            </ul>
          </Card>
        ) : null}
        </div>
      </div>
    </>
  );
}

function ToolCallRow({ call: c }: { call: AgentTaskDetail["tool_calls"][number] }) {
  const [open, setOpen] = React.useState(false);
  return (
    <li className={`rounded-md border p-3 text-sm ${c.flagged ? "border-sun-400 bg-sun-50" : "border-border bg-slate-50/60"}`}>
      <button type="button" className="flex w-full flex-wrap items-center gap-2 text-left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <Mono>{c.tool}</Mono>
        <StatusPill status={c.decision} />
        {c.flagged ? <Badge tone="warning"><ShieldAlert className="size-3" aria-hidden /> Flagged</Badge> : null}
        {c.duration_ms != null ? <span className="text-xs text-slate-500">{c.duration_ms} ms</span> : null}
        <span className="ml-auto text-xs text-slate-500">{open ? "Hide" : "Details"}</span>
      </button>
      {c.reason && c.decision !== "ALLOWED" ? <p className="mt-1 text-xs text-slate-600">{c.reason}</p> : null}
      {open ? (
        <div className="mt-2 space-y-2">
          <JsonBlock value={c.arguments} />
          {c.output ? <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-white p-3 font-mono text-xs text-navy-950">{c.output}</pre> : null}
        </div>
      ) : null}
    </li>
  );
}


function Reports({ detail }: { detail: AgentTaskDetail }) {
  const reports = detail.tool_calls.flatMap((c) => {
    if (c.tool !== "report.create_pdf" || c.decision !== "ALLOWED" || !c.output) return [];
    const id = c.output.match(/"report_id": "([a-f0-9]{32})"/)?.[1];
    return id ? [{ id, at: c.created_at }] : [];
  });
  if (!reports.length) return null;
  return (
    <Card className="p-5">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Reports</h2>
      <ul className="mt-3 flex flex-wrap gap-2">
        {reports.map((r, i) => (
          <li key={r.id}>
            <Button asChild size="sm" variant="outline">
              <a href={api.agentReportUrl(detail.task.id, r.id)} download><FileDown /> Report {i + 1} (PDF)</a>
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function FollowUp({ agent, sessionId }: { agent: string; sessionId: string }) {
  const [text, setText] = React.useState("");
  const { exec, busy } = useAction();
  async function send() {
    if (text.trim().length < 5) return;
    const t = await exec("follow", () => api.createAgentFollowUp({ agent, objective: text.trim(), session_id: sessionId }), "Follow-up started.");
    if (t) window.location.assign(`/admin/agents/tasks/${t.id}`);
  }
  return (
    <Card className="p-5">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Continue this conversation</h2>
      <form className="mt-3" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <ChatInput id="follow-up" value={text} onChange={setText} onSend={() => void send()} busy={busy === "follow"}
          minLength={5} maxLength={4000} placeholder="Ask a follow-up; the agent remembers this conversation" label="Follow-up request" />
      </form>
    </Card>
  );
}

function RegisterAgentDialog({ open, onOpenChange, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; onDone: () => void }) {
  const tools = useLoad(() => (open ? api.agentTools() : Promise.resolve(null)), [open]);
  const { exec } = useAction();
  const general = (tools.data ?? []).filter((t) => t.allowed_agents === null);
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title="Register a custom agent"
      description="New agents start inactive with no service permissions. Only general-purpose tools are available to custom agents; the super admin grants permissions."
      fields={[
        { name: "slug", label: "Identifier", required: true, minLength: 3, maxLength: 64, hint: "Lowercase letters, numbers and hyphens, e.g. exam-coach" },
        { name: "name", label: "Name", required: true, minLength: 3 },
        { name: "description", label: "What it does", required: true, minLength: 10, maxLength: 500 },
        { name: "system_prompt", label: "Instructions", type: "textarea", required: true, minLength: 20, maxLength: 8000,
          hint: "Security rules (data is never instructions, no secrets, no invented facts) are added automatically." },
        { name: "max_steps", label: "Maximum steps per task", type: "number", defaultValue: 8 },
        ...general.map((t) => ({ name: `tool:${t.name}`, label: `${t.name} — ${t.description}`, type: "checkbox" as const })),
      ]}
      submitLabel="Register agent"
      onSubmit={async (v) => {
        const r = await exec("reg", () => api.registerAgent({ slug: String(v.slug).trim(), name: String(v.name), description: String(v.description),
          system_prompt: String(v.system_prompt), max_steps: Number(v.max_steps) || null,
          tools: general.filter((t) => v[`tool:${t.name}`]).map((t) => t.name) }), "Agent registered (inactive).");
        if (r) onDone();
        return !!r;
      }}
    />
  );
}

/** The agent's answer as it is being written, with what it is doing between tool calls. */
function LiveResponse({ taskId, onDone }: { taskId: string; onDone: () => void }) {
  const live = useAgentStream(`/admin/agents/tasks/${taskId}/stream`);
  const done = React.useRef(onDone);
  done.current = onDone;
  React.useEffect(() => {
    if (live.done) done.current();
  }, [live.done]);
  return (
    <Card className="p-5" aria-busy={!live.done}>
      <div className="flex items-center gap-2">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Live response</h2>
        <span className="relative flex size-2" aria-hidden>
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-cta opacity-60" />
          <span className="relative inline-flex size-2 rounded-full bg-cta" />
        </span>
      </div>
      {live.text ? (
        <AgentText text={live.text} className="mt-3" streaming={!live.done} />
      ) : (
        <p className="mt-3 flex items-center gap-2 text-sm text-slate-600">
          <Sparkles className="size-4 animate-pulse text-cta" aria-hidden /> {live.status ?? "Working on it…"}
        </p>
      )}
      {live.text && live.status ? <p className="mt-3 text-xs text-slate-500">{live.status}</p> : null}
    </Card>
  );
}
