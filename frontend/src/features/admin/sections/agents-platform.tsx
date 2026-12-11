"use client";

import { BellRing, BookOpen, Bot, Check, ExternalLink, Plus, ShieldAlert, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { AgentInfo, PublishingReview, ResearchFinding } from "@/lib/api/types";
import { formatDateTime } from "@/lib/utils";
import * as api from "../api";
import {
  DataTable, DeleteButton, FilterSelect, type FieldSpec, FormDialog, Mono, Pager, StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";

const CATEGORIES = ["nursing", "admissions", "recruitment", "graduate_trainee", "aptitude_test", "exam_registration", "scholarship", "policy"];
const SEVERITY_TONE = { INFO: "navy", WARNING: "warning", CRITICAL: "danger" } as const;
const humanCheck = (k: string) => k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

// ================================================================================================ research
export function ResearchPanel() {
  const { can } = useSession();
  return (
    <div className="space-y-8">
      {can("jobs.publish") ? <ReviewsBlock /> : null}
      <FindingsBlock />
      <SourcesBlock />
    </div>
  );
}

function ReviewsBlock() {
  const list = useList((q) => api.publishingReviews(q), { status: "PENDING" });
  const { exec, busy } = useAction();
  const reject = useDialog<PublishingReview>();
  return (
    <section>
      <h2 className="mb-1 text-base font-semibold text-navy-950">Editorial reviews</h2>
      <p className="mb-4 text-sm text-slate-600">Agent-drafted posts that passed the automatic checks. Publishing them is always your decision.</p>
      {list.data && !list.data.items.length ? <Card className="p-6 text-center text-sm text-slate-600">No drafts waiting for review.</Card> : (
        <ul className="grid auto-rows-fr gap-4 lg:grid-cols-2">
          {(list.data?.items ?? []).map((r) => (
            <li key={r.id} className="flex">
              <Card className="flex w-full flex-col p-5">
                <div className="flex items-center justify-between gap-2">
                  <StatusPill status={r.status} />
                  <Link href={`/admin/jobs?id=${r.job_id}`} className="inline-flex items-center gap-1 text-sm font-medium text-emerald-800 hover:underline">
                    Open draft <ExternalLink className="size-3.5" aria-hidden />
                  </Link>
                </div>
                <ul className="mt-3 grid flex-1 grid-cols-2 gap-1.5 text-sm">
                  {Object.entries(r.checks).filter(([k]) => k !== "passed").map(([k, v]) => (
                    <li key={k} className="flex items-center gap-1.5">
                      {v ? <Check className="size-4 text-emerald-700" aria-hidden /> : <X className="size-4 text-red-700" aria-hidden />}
                      <span className={v ? "text-slate-700" : "font-medium text-red-800"}>{humanCheck(k)}</span>
                    </li>
                  ))}
                </ul>
                {r.status === "PENDING" ? (
                  <div className="mt-4 flex gap-2">
                    <Button size="sm" loading={busy === r.id} onClick={async () => { if (await exec(r.id, () => api.decidePublishing(r.id, "APPROVE"), "Published.")) list.reload(); }}><Check /> Approve & publish</Button>
                    <Button size="sm" variant="outline" onClick={() => reject.open(r)}><X /> Reject</Button>
                  </div>
                ) : null}
              </Card>
            </li>
          ))}
        </ul>
      )}
      <FormDialog {...reject.props} title="Reject draft" fields={[{ name: "note", label: "Reason", type: "textarea", maxLength: 500 }]} submitLabel="Reject"
        onSubmit={async (v) => { const ok = reject.target && await exec("rej", () => api.decidePublishing(reject.target!.id, "REJECT", String(v.note || "")), "Rejected."); if (ok) list.reload(); return !!ok; }} />
    </section>
  );
}

function FindingsBlock() {
  const { can } = useSession();
  const list = useList((q) => api.researchFindings(q), { status: "" });
  const { exec } = useAction();
  return (
    <section>
      <h2 className="mb-3 text-base font-semibold text-navy-950">Findings</h2>
      <Toolbar><FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["NEW", "VERIFIED", "DRAFTED", "PUBLISHED", "REJECTED", "EXPIRED"]} /></Toolbar>
      <DataTable<ResearchFinding>
        caption="Research findings" rows={list.data?.items} loading={list.loading && !list.data} error={list.error} onRetry={list.reload}
        empty="No findings yet. The research agent records verified announcements here."
        columns={[
          { header: "Announcement", cell: (f) => (
            <div className="max-w-md">
              <a href={f.url} target="_blank" rel="noopener noreferrer" className="font-medium text-navy-950 underline-offset-4 hover:underline">{f.title}</a>
              <p className="line-clamp-2 text-xs text-slate-500">{f.summary}</p>
            </div>
          ) },
          { header: "Credibility", cell: (f) => <Badge tone={f.credibility_score >= 80 ? "success" : f.credibility_score >= 55 ? "warning" : "danger"}>{f.credibility_score}</Badge> },
          { header: "Risk", cell: (f) => (f.fraud_signals.length ? <span className="flex items-center gap-1 text-xs font-medium text-red-800"><ShieldAlert className="size-4" aria-hidden />{f.fraud_signals.join("; ")}</span> : <span className="text-xs text-slate-500">None found</span>) },
          { header: "Deadline", cell: (f) => (f.deadline_at ? formatDateTime(f.deadline_at) : "—") },
          { header: "Status", cell: (f) => <StatusPill status={f.status} /> },
          { header: "", align: "right", cell: (f) => (can("jobs.publish") && f.status === "NEW" ? (
            <div className="flex justify-end gap-1">
              <Button size="sm" variant="outline" onClick={async () => { if (await exec("v", () => api.decideFinding(f.id, "VERIFIED"), "Marked verified.")) list.reload(); }}>Verify</Button>
              <Button size="sm" variant="ghost" onClick={async () => { if (await exec("r", () => api.decideFinding(f.id, "REJECTED"), "Rejected.")) list.reload(); }}>Reject</Button>
            </div>
          ) : null) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </section>
  );
}

function SourcesBlock() {
  const { can } = useSession();
  const sources = useLoad(() => api.researchSources(), []);
  const add = useDialog();
  const { exec } = useAction();
  return (
    <section>
      <div className="mb-3 flex items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-navy-950">Monitored sources</h2>
          <p className="text-sm text-slate-600">Official pages checked automatically for changes (robots.txt respected).</p>
        </div>
        {can("jobs.publish") ? <Button size="sm" onClick={() => add.open(true)}><Plus /> Add source</Button> : null}
      </div>
      <DataTable
        caption="Research sources" rows={sources.data} loading={sources.loading} error={sources.error} onRetry={sources.reload}
        empty="No sources yet. Add official sites such as JAMB, nursing schools or employers' career pages."
        columns={[
          { header: "Source", cell: (s) => <div><p className="font-medium text-navy-950">{s.name}</p><Mono>{s.url}</Mono></div> },
          { header: "Category", cell: (s) => s.category.replace(/_/g, " ") },
          { header: "Credibility", cell: (s) => <StatusPill status={s.credibility === "HIGH" ? "ACTIVE" : s.credibility === "LOW" ? "FAILED" : "PENDING"} /> },
          { header: "Last check", cell: (s) => (s.last_checked_at ? `${formatDateTime(s.last_checked_at)} · ${s.last_status ?? ""}` : "Not yet") },
          { header: "", align: "right", cell: (s) => (can("jobs.publish") ? (
            <div className="flex justify-end gap-1">
              <Button size="sm" variant="ghost" onClick={async () => { if (await exec("t", () => api.updateResearchSource(s.id, { active: !s.active }), s.active ? "Paused." : "Resumed.")) sources.reload(); }}>{s.active ? "Pause" : "Resume"}</Button>
              <DeleteButton what="source" name={s.name} onDelete={() => api.deleteResearchSource(s.id)} onDone={sources.reload}
                note="Findings already recorded from this source are kept. To stop checking it for a while, pause it instead." />
            </div>
          ) : null) },
        ]}
      />
      <FormDialog {...add.props} title="Add research source" fields={[
        { name: "name", label: "Name", required: true, minLength: 3 },
        { name: "url", label: "Official URL", required: true, hint: "Prefer .gov.ng, .edu.ng or the employer's own site." },
        { name: "category", label: "Category", type: "select", required: true, options: CATEGORIES.map((c) => ({ value: c, label: c.replace(/_/g, " ") })) },
        { name: "check_interval_hours", label: "Check every (hours)", type: "number", defaultValue: 24 },
      ]} submitLabel="Add source" onSubmit={async (v) => {
        const r = await exec("add", () => api.addResearchSource({ name: String(v.name), url: String(v.url), category: String(v.category), check_interval_hours: Number(v.check_interval_hours) || 24 }), "Source added.");
        if (r) sources.reload();
        return !!r;
      }} />
    </section>
  );
}

// ================================================================================================ knowledge & memory
export function KnowledgePanel() {
  const { can } = useSession();
  const docs = useList((q) => api.listKnowledge(q), {});
  const mems = useList((q) => api.listMemories(q), { scope: "" });
  const addDoc = useDialog();
  const addMem = useDialog();
  const { exec } = useAction();
  return (
    <div className="space-y-8">
      <section>
        <div className="mb-3 flex items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-navy-950"><BookOpen className="size-5 text-emerald-700" aria-hidden /> Knowledge base</h2>
            <p className="text-sm text-slate-600">Policies, guides and FAQs agents may consult. Visibility controls which tasks can retrieve each document.</p>
          </div>
          {can("agents.manage") ? <Button size="sm" onClick={() => addDoc.open(true)}><Plus /> Add document</Button> : null}
        </div>
        <DataTable caption="Knowledge documents" rows={docs.data?.items} loading={docs.loading && !docs.data} error={docs.error} onRetry={docs.reload}
          empty="No documents yet."
          columns={[
            { header: "Title", cell: (d) => <span className="font-medium text-navy-950">{d.title}</span> },
            { header: "Visible to", cell: (d) => (d.visibility === "RESTRICTED" ? <>Holders of <Mono>{d.required_permission}</Mono></> : d.visibility === "PUBLIC" ? "Everyone (incl. customer assistant)" : "Staff") },
            { header: "Sensitivity", cell: (d) => d.sensitivity.toLowerCase() },
            { header: "Added", cell: (d) => formatDateTime(d.created_at) },
            { header: "", align: "right", cell: (d) => (can("agents.manage") ? <DeleteButton what="document" name={d.title} onDelete={() => api.deleteKnowledge(d.id)} onDone={docs.reload} note="Agents will no longer be able to look this up." /> : null) },
          ]}
        />
      </section>
      <section>
        <div className="mb-3 flex items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-navy-950">Memories</h2>
            <p className="text-sm text-slate-600">Facts remembered across tasks, with their source and expiry. Customer memories are only ever used in that customer's own conversations.</p>
          </div>
          {can("agents.manage") ? <Button size="sm" variant="outline" onClick={() => addMem.open(true)}><Plus /> Organisation fact</Button> : null}
        </div>
        <Toolbar><FilterSelect label="Scope" value={mems.filters.scope} onChange={(v) => mems.setFilter("scope", v)} options={["USER", "AGENT", "ORG"]} /></Toolbar>
        <DataTable caption="Memories" rows={mems.data?.items} loading={mems.loading && !mems.data} error={mems.error} onRetry={mems.reload}
          empty="Nothing remembered yet."
          columns={[
            { header: "Fact", cell: (m) => <span className="line-clamp-2 max-w-lg">{m.content}</span> },
            { header: "Scope", cell: (m) => m.scope.toLowerCase() },
            { header: "Source", cell: (m) => <span className="text-xs">{m.trust === "HUMAN" ? "Staff" : "Agent"} · <Mono>{m.provenance.slice(0, 40)}</Mono></span> },
            { header: "Expires", cell: (m) => formatDateTime(m.expires_at) },
            { header: "", align: "right", cell: (m) => <DeleteButton what="memory" name={m.content.slice(0, 60)} onDelete={() => api.deleteMemory(m.id)} onDone={mems.reload} /> },
          ]}
        />
        {mems.data ? <Pager page={mems.page} pageSize={mems.pageSize} total={mems.data.total} onPage={mems.setPage} /> : null}
      </section>
      <FormDialog {...addDoc.props} title="Add knowledge document" fields={[
        { name: "title", label: "Title", required: true, minLength: 3 },
        { name: "content", label: "Content", type: "textarea", required: true, minLength: 20, hint: "Plain text. It is split into searchable passages automatically." },
        { name: "visibility", label: "Visible to", type: "select", required: true, defaultValue: "STAFF", options: [
          { value: "STAFF", label: "Staff tasks" }, { value: "PUBLIC", label: "Everyone, including the customer assistant" }, { value: "RESTRICTED", label: "Only tasks with a specific permission" }] },
        { name: "required_permission", label: "Required permission (restricted only)", hint: "e.g. reports.read" },
        { name: "sensitivity", label: "Sensitivity", type: "select", defaultValue: "INTERNAL", options: ["PUBLIC", "INTERNAL", "CONFIDENTIAL"].map((s) => ({ value: s, label: s.toLowerCase() })) },
        { name: "source_url", label: "Source link (optional)" },
      ]} submitLabel="Add document" onSubmit={async (v) => {
        const r = await exec("doc", () => api.addKnowledge({ title: String(v.title), content: String(v.content), visibility: String(v.visibility),
          required_permission: v.required_permission ? String(v.required_permission) : null, sensitivity: String(v.sensitivity || "INTERNAL"),
          source_url: v.source_url ? String(v.source_url) : null }), "Document added and indexed.");
        if (r) docs.reload();
        return !!r;
      }} />
      <FormDialog {...addMem.props} title="Add organisation fact" fields={[
        { name: "content", label: "Fact", type: "textarea", required: true, minLength: 3 },
        { name: "sensitivity", label: "Sensitivity", type: "select", defaultValue: "INTERNAL", options: ["PUBLIC", "INTERNAL", "CONFIDENTIAL"].map((s) => ({ value: s, label: s.toLowerCase() })) },
      ]} submitLabel="Save" onSubmit={async (v) => { const r = await exec("mem", () => api.addOrgMemory(String(v.content), String(v.sensitivity || "INTERNAL")), "Saved."); if (r) mems.reload(); return !!r; }} />
    </div>
  );
}

// ================================================================================================ schedules
export function SchedulesPanel({ agents }: { agents: AgentInfo[] }) {
  const { can } = useSession();
  const list = useLoad(() => api.agentSchedules(), []);
  const events = useLoad(() => api.triggerableEvents(), []);
  const create = useDialog();
  const { exec } = useAction();
  const names = Object.fromEntries(agents.map((a) => [a.id, a.name]));
  return (
    <>
      <div className="mb-4 flex items-center justify-between gap-3">
        <p className="text-sm text-slate-600">Recurring or event-triggered work. Each schedule runs with its creator's current permissions and stops if that account is suspended.</p>
        {can("agents.manage") ? <Button size="sm" onClick={() => create.open(true)}><Plus /> New schedule</Button> : null}
      </div>
      <DataTable caption="Agent schedules" rows={list.data} loading={list.loading} error={list.error} onRetry={list.reload}
        empty="No schedules yet."
        columns={[
          { header: "Name", cell: (s) => <div><p className="font-medium text-navy-950">{s.name}</p><p className="line-clamp-1 max-w-md text-xs text-slate-500">{s.objective}</p></div> },
          { header: "Agent", cell: (s) => names[s.agent_id] ?? "—" },
          { header: "Runs", cell: (s) => (s.kind === "INTERVAL" ? `Every ${s.interval_minutes! >= 60 ? `${Math.round(s.interval_minutes! / 60)} h` : `${s.interval_minutes} min`}` : <>On <Mono>{s.event_type}</Mono></>) },
          { header: "Next / last", cell: (s) => <span className="text-xs">{s.next_run_at ? formatDateTime(s.next_run_at) : "—"}<br />{s.last_task_id ? <Link className="underline" href={`/admin/agents/tasks/${s.last_task_id}`}>last run</Link> : "never run"}</span> },
          { header: "Status", cell: (s) => <StatusPill status={s.enabled ? "ACTIVE" : "DISABLED"} /> },
          { header: "", align: "right", cell: (s) => (can("agents.manage") ? (
            <div className="flex justify-end gap-1">
              <Button size="sm" variant="ghost" onClick={async () => { if (await exec("t", () => api.updateSchedule(s.id, { enabled: !s.enabled }), s.enabled ? "Paused." : "Enabled.")) list.reload(); }}>{s.enabled ? "Pause" : "Enable"}</Button>
              <DeleteButton what="schedule" name={s.name} onDelete={() => api.deleteSchedule(s.id)} onDone={list.reload} note="To stop it for a while, pause it instead." />
            </div>
          ) : null) },
        ]}
      />
      <FormDialog {...create.props} title="New schedule" fields={[
        { name: "agent", label: "Agent", type: "select", required: true, options: agents.filter((a) => a.status === "ACTIVE").map((a) => ({ value: a.slug, label: a.name })) },
        { name: "name", label: "Name", required: true, minLength: 3 },
        { name: "objective", label: "Objective", type: "textarea", required: true, minLength: 10 },
        { name: "kind", label: "Trigger", type: "select", required: true, defaultValue: "INTERVAL", options: [{ value: "INTERVAL", label: "On a timer" }, { value: "EVENT", label: "When an event happens" }] },
        { name: "interval_minutes", label: "Every (minutes, timer only)", type: "number", defaultValue: 1440 },
        { name: "event_type", label: "Event (event only)", type: "select", options: [{ value: "", label: "—" }, ...(events.data ?? []).map((e) => ({ value: e, label: e }))] },
      ] as FieldSpec[]} submitLabel="Create schedule" onSubmit={async (v) => {
        const interval = v.kind === "INTERVAL";
        const r = await exec("c", () => api.createSchedule({ agent: String(v.agent), name: String(v.name), objective: String(v.objective), kind: interval ? "INTERVAL" : "EVENT",
          interval_minutes: interval ? Number(v.interval_minutes) || 1440 : null, event_type: interval ? null : String(v.event_type || "") }), "Schedule created.");
        if (r) list.reload();
        return !!r;
      }} />
    </>
  );
}

// ================================================================================================ monitoring
export function MonitoringPanel() {
  const [days, setDays] = React.useState("7");
  const metrics = useLoad(() => api.agentMetrics(Number(days)), [days]);
  const events = useList((q) => api.agentEvents(q), { unacknowledged: "true" });
  const { exec } = useAction();
  const m = metrics.data;
  return (
    <div className="space-y-6">
      {m ? (
        <div className="grid auto-rows-fr gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[["Open alerts", m.open_alerts], ["Pending approvals", m.pending_approvals], ["Flagged tasks", m.flagged_tasks], ["Delegations", m.delegations]].map(([k, v]) => (
            <Card key={k} className="p-5"><p className="text-sm text-slate-600">{k}</p><p className="mt-1 text-2xl font-bold tabular-nums text-navy-950">{v}</p></Card>
          ))}
        </div>
      ) : null}
      <section>
        <h2 className="mb-3 flex items-center gap-2 text-base font-semibold text-navy-950"><BellRing className="size-5 text-sun-700" aria-hidden /> Alerts</h2>
        {events.data && !events.data.items.length ? <Alert tone="success" title="No open alerts">Failure spikes, budget warnings and security signals appear here.</Alert> : (
          <ul className="space-y-2">
            {(events.data?.items ?? []).map((e) => (
              <li key={e.id} className="flex items-start gap-3 rounded-lg border border-border bg-white p-4">
                <Badge tone={SEVERITY_TONE[e.severity]}>{e.severity}</Badge>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium text-navy-950">{e.message}</p>
                  <p className="text-xs text-slate-500"><Mono>{e.type}</Mono> · {formatDateTime(e.created_at)}{e.task_id ? <> · <Link className="underline" href={`/admin/agents/tasks/${e.task_id}`}>task</Link></> : null}</p>
                </div>
                <Button size="sm" variant="outline" onClick={async () => { if (await exec("a", () => api.acknowledgeAgentEvent(e.id), "Acknowledged.")) events.reload(); }}>Acknowledge</Button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-navy-950">Agent performance</h2>
          <FilterSelect label="Period" value={days} onChange={setDays} options={[{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }]} />
        </div>
        <DataTable caption="Agent performance" rows={m ? Object.entries(m.agents).map(([slug, r]) => ({ id: slug, slug, ...r })) : undefined} loading={metrics.loading}
          empty="No finished tasks in this period."
          columns={[
            { header: "Agent", cell: (r) => <Mono>{r.slug}</Mono> },
            { header: "Completed", align: "right", cell: (r) => r.completed },
            { header: "Failed", align: "right", cell: (r) => r.failed },
            { header: "Success rate", align: "right", cell: (r) => (r.success_rate == null ? "—" : `${Math.round(r.success_rate * 100)}%`) },
            { header: "Avg time", align: "right", cell: (r) => (r.avg_seconds == null ? "—" : `${r.avg_seconds}s`) },
          ]}
        />
      </section>
      {m ? (
        <section>
          <h2 className="mb-3 text-base font-semibold text-navy-950">Tool usage</h2>
          <DataTable caption="Tool usage" rows={Object.entries(m.tool_usage).map(([tool, d]) => ({ id: tool, tool, allowed: d.ALLOWED ?? 0, denied: d.DENIED ?? 0, failed: d.FAILED ?? 0, waiting: d.APPROVAL_REQUIRED ?? 0 }))} empty="No tool calls in this period."
            columns={[
              { header: "Tool", cell: (r) => <Mono>{r.tool}</Mono> },
              { header: "Allowed", align: "right", cell: (r) => r.allowed },
              { header: "Denied", align: "right", cell: (r) => r.denied },
              { header: "Failed", align: "right", cell: (r) => r.failed },
              { header: "Awaiting approval", align: "right", cell: (r) => r.waiting },
            ]}
          />
        </section>
      ) : null}
    </div>
  );
}

// ================================================================================================ agent configuration
export function ConfigureAgentDialog({ slug, open, onOpenChange, onSaved }: { slug: string | null; open: boolean; onOpenChange: (o: boolean) => void; onSaved: () => void }) {
  const { user } = useSession();
  const isOwner = !!user?.roles.includes("super_admin");
  const detail = useLoad(() => (slug ? api.agentDetail(slug) : Promise.resolve(null)), [slug]);
  const tools = useLoad(() => api.agentTools(), []);
  const { exec } = useAction();
  const a = detail.data;
  if (!a || !tools.data) return null;
  const usable = tools.data.filter((t) => t.allowed_agents === null || t.allowed_agents.includes(a.slug));
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title={`Configure ${a.name}`}
      description="Tools the agent may use, its step limit and daily budget. Changes apply to new tasks."
      fields={[
        { name: "max_steps", label: "Maximum steps per task", type: "number", defaultValue: a.max_steps ?? 8 },
        { name: "daily_budget_usd", label: "Daily budget (USD, blank = global limit only)", defaultValue: a.daily_budget_usd ?? "" },
        ...usable.map((t) => ({ name: `tool:${t.name}`, label: `${t.name} — ${t.risk.toLowerCase()} risk`, type: "checkbox" as const, defaultValue: a.allowed_tools.includes(t.name), hint: t.description })),
        ...(isOwner ? [{ name: "permissions", label: "Service permissions (super admin only)", type: "textarea" as const, defaultValue: a.permissions.join(", "),
          hint: "Comma-separated permission codes. The agent can never exceed the permissions of the person who starts a task." }] : []),
      ]}
      submitLabel="Save configuration"
      onSubmit={async (v) => {
        const selected = usable.filter((t) => v[`tool:${t.name}`]).map((t) => t.name);
        const budget = String(v.daily_budget_usd ?? "").trim();
        const ok1 = await exec("cfg", () => api.configureAgent(a.slug, { max_steps: Number(v.max_steps) || null, daily_budget_usd: budget === "" ? null : Number(budget) }));
        const ok2 = ok1 && await exec("tools", () => api.setAgentTools(a.slug, selected), isOwner ? undefined : "Configuration saved.");
        if (ok2 && isOwner) {
          const perms = String(v.permissions ?? "").split(",").map((p) => p.trim()).filter(Boolean);
          if (!(await exec("perms", () => api.setAgentPermissions(a.slug, perms), "Configuration saved."))) return false;
        }
        if (ok2) onSaved();
        return !!ok2;
      }}
    />
  );
}

// ================================================================================================ dashboard card
export function AgentsDashboardCard() {
  const { can } = useSession();
  const control = useLoad(() => (can("agents.read") ? api.agentControl() : Promise.resolve(null)), []);
  const providers = useLoad(() => (can("agents.read") ? api.agentProviders() : Promise.resolve(null)), []);
  const metrics = useLoad(() => (can("agents.read") ? api.agentMetrics(1) : Promise.resolve(null)), []);
  if (!can("agents.run") && !can("agents.approve")) return null;
  const ctl = control.data;
  const on = ctl ? ctl.deployment_enabled && ctl.enabled : null;
  const healthy = providers.data?.providers.filter((p) => p.circuit !== "open").length ?? null;
  return (
    <Card className="mb-6 overflow-hidden border-navy-200">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-gradient-to-r from-sidebar-2 to-sidebar p-5 text-white">
        <div className="flex items-center gap-3">
          <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-[var(--admin-blush,#fbd3e3)] text-[var(--admin-ink,#1f3d8f)]"><Bot className="size-6" aria-hidden /></span>
          <div>
            <h2 className="text-lg font-semibold">AI agents</h2>
            <p className="text-sm text-navy-200">
              {on === null ? "Research, content, support, monitoring and more — working under your approvals."
                : on ? `Running · ${healthy ?? 0} AI provider${healthy === 1 ? "" : "s"} available` : "Stopped — open the console to resume."}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          {can("agents.run") ? <Button asChild><Link href="/admin/agents">Start a task</Link></Button> : null}
          <Button asChild variant="outline" className="border-white/30 bg-transparent text-white hover:bg-white/10 hover:text-white"><Link href="/admin/agents">Open console</Link></Button>
        </div>
      </div>
      {metrics.data ? (
        <dl className="grid grid-cols-2 divide-x divide-border text-center sm:grid-cols-4">
          {[["Awaiting your approval", metrics.data.pending_approvals], ["Open alerts", metrics.data.open_alerts],
            ["Tasks today", Object.values(metrics.data.agents).reduce((n, a) => n + a.completed + a.failed + a.other, 0)],
            ["Research findings", Object.values(metrics.data.research).reduce((n, v) => n + v, 0)]].map(([k, v]) => (
            <div key={k as string} className="p-4">
              <dt className="text-xs text-slate-500">{k}</dt>
              <dd className="mt-1 text-xl font-bold tabular-nums text-navy-950">{v}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </Card>
  );
}
