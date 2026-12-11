"use client";

import { Archive, CalendarClock, ExternalLink, History, Pencil, Plus, Send } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useSession } from "@/features/auth/session-provider";
import type { AdminJob, ContentPage, EmploymentType, Revision } from "@/lib/api/types";
import { NIGERIAN_STATES, stateName } from "@/lib/nigeria";
import { employmentLabel, formatDate, formatDateTime, fromNigeriaInput, toNigeriaInput } from "@/lib/utils";
import * as api from "../api";
import {
  AdminHeader, DataTable, DeleteButton, Drawer, DrawerSection, type FieldSpec, FilterSelect, FormDialog, type FormValues, JsonBlock, KeyValues, Mono, Pager,
  SearchBox, StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";

const EMPLOYMENT: EmploymentType[] = ["FULL_TIME", "PART_TIME", "CONTRACT", "INTERNSHIP", "NYSC", "GRADUATE_TRAINEE", "VOLUNTEER"];
const toLocalInput = toNigeriaInput;

function Revisions({ load }: { load: () => Promise<Revision[]> }) {
  const revs = useLoad(load, []);
  const [open, setOpen] = React.useState<string | null>(null);
  if (revs.loading) return <p className="text-sm text-slate-600">Loading…</p>;
  if (!revs.data?.length) return <p className="text-sm text-slate-600">No revisions recorded.</p>;
  return (
    <ol className="space-y-2">
      {revs.data.map((r) => (
        <li key={r.id} className="rounded-md border border-border">
          <button type="button" className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left text-sm" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
            <span><span className="font-semibold text-navy-950">Rev {r.revision}</span> · {r.change_note ?? "No note"}</span>
            <span className="text-xs text-slate-600">{formatDateTime(r.created_at)}</span>
          </button>
          {open === r.id ? <div className="border-t border-border p-3"><JsonBlock value={r.snapshot} /></div> : null}
        </li>
      ))}
    </ol>
  );
}

// ================================================================================================ jobs
export function JobsSection() {
  const { can } = useSession();
  const list = useList((q) => api.listAdminJobs(q), { status: "", q: "" });
  const refs = useLoad(async () => ({ employers: await api.adminEmployers().catch(() => []), categories: await api.adminJobCategories().catch(() => []) }), []);
  const [selected, setSelected] = React.useState<AdminJob | null>(null);
  const { exec, busy } = useAction();
  const form = useDialog<AdminJob | "new">();
  const schedule = useDialog<AdminJob>();
  const editing = form.target && form.target !== "new" ? form.target : null;
  // Deep link (e.g. from an editorial review): /admin/jobs?id=<job id> opens that post directly.
  React.useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("id");
    if (id && /^[0-9a-f-]{36}$/i.test(id)) api.getAdminJob(id).then(setSelected).catch(() => undefined);
  }, []);

  const fields: FieldSpec[] = [
    { name: "title", label: "Title", required: true, minLength: 3, maxLength: 200, defaultValue: editing?.title },
    { name: "employer_id", label: "Employer", type: "select", options: refs.data?.employers.map((e) => ({ value: e.id, label: e.name })), defaultValue: editing?.employer?.id },
    { name: "job_category_id", label: "Category", type: "select", options: refs.data?.categories.map((c) => ({ value: c.id, label: c.name })), defaultValue: editing?.category?.id },
    { name: "summary", label: "Summary", type: "textarea", maxLength: 500, defaultValue: editing?.summary },
    { name: "description", label: "Full description (HTML allowed; sanitised by the server)", type: "textarea", maxLength: 50000, defaultValue: editing?.description },
    { name: "eligibility", label: "Eligibility", type: "textarea", maxLength: 10000, defaultValue: editing?.eligibility },
    { name: "application_instructions", label: "How to apply", type: "textarea", maxLength: 10000, defaultValue: editing?.application_instructions },
    { name: "external_application_url", label: "Official application link", maxLength: 2083, hint: "Must be the employer's official portal (https://).", defaultValue: editing?.external_application_url },
    { name: "location", label: "Location", maxLength: 120, defaultValue: editing?.location },
    { name: "state", label: "State", type: "select", options: NIGERIAN_STATES.map((s) => ({ value: s.code, label: s.name })), defaultValue: editing?.state },
    { name: "employment_type", label: "Employment type", type: "select", options: EMPLOYMENT.map((e) => ({ value: e, label: employmentLabel(e)! })), defaultValue: editing?.employment_type },
    { name: "application_deadline", label: "Application deadline (Nigeria time)", type: "datetime-local", defaultValue: toLocalInput(editing?.application_deadline) },
    { name: "change_note", label: "Change note", maxLength: 300, hint: "Shown in the revision history." },
  ];

  async function save(v: FormValues) {
    const url = String(v.external_application_url);
    if (url && !/^https:\/\//.test(url)) return toast.error("The application link must start with https://"), false;
    const body = Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x === "" ? null : x]));
    if (body.application_deadline) body.application_deadline = fromNigeriaInput(String(body.application_deadline));
    const r = await exec("save", () => (editing ? api.updateJob(editing.id, body) : api.createJob(body as never)), editing ? "Saved." : "Draft created.");
    if (r) { list.reload(); if (selected?.id === r.id) setSelected(r); }
    return !!r;
  }

  return (
    <>
      <AdminHeader title="Job updates" description="Recruitment posts summarised from official adverts. Reading and applying is always free." actions={can("jobs.create") ? <Button onClick={() => form.open("new")}><Plus /> New job update</Button> : null} />
      <Toolbar>
        <SearchBox label="Search job updates" placeholder="Title, employer or location" value={list.filters.q} onChange={(v) => list.setFilter("q", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["DRAFT", "SCHEDULED", "PUBLISHED", "EXPIRED", "ARCHIVED"]} />
      </Toolbar>
      <DataTable
        caption="Job updates"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (j) => setSelected(await api.getAdminJob(j.id).catch(() => j))}
        columns={[
          { header: "Title", cell: (j) => j.title },
          { header: "Employer", cell: (j) => j.employer?.name ?? "—" },
          { header: "Deadline", cell: (j) => (j.application_deadline ? formatDate(j.application_deadline) : "Rolling") },
          { header: "Updated", cell: (j) => formatDate(j.updated_at) },
          { header: "Status", cell: (j) => <StatusPill status={j.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.title ?? ""}>
        {selected ? (
          <>
            <DrawerSection title="Post" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[
                ["Employer", selected.employer?.name], ["Category", selected.category?.name], ["Type", employmentLabel(selected.employment_type)],
                ["Location", [selected.location, stateName(selected.state)].filter(Boolean).join(", ") || "—"], ["Deadline", selected.application_deadline ? formatDateTime(selected.application_deadline) : "Rolling"],
                ["Scheduled for", selected.publish_at ? formatDateTime(selected.publish_at) : "—"], ["Published", selected.published_at ? formatDateTime(selected.published_at) : "—"],
                ["Apply link", selected.external_application_url ? <a key="a" href={selected.external_application_url} target="_blank" rel="noopener noreferrer nofollow" className="text-emerald-800 underline">Open <ExternalLink className="inline size-3" aria-hidden /></a> : "—"],
              ]} />
              <div className="mt-4 flex flex-wrap gap-2">
                {can("jobs.create") ? <Button size="sm" variant="outline" onClick={() => form.open(selected)}><Pencil /> Edit</Button> : null}
                {can("jobs.publish") && ["DRAFT", "SCHEDULED"].includes(selected.status) ? (
                  <>
                    <Button size="sm" loading={busy === "pub"} onClick={async () => { const r = await exec("pub", () => api.publishJob(selected.id), "Published."); if (r) { setSelected(r); list.reload(); } }}><Send /> Publish now</Button>
                    <Button size="sm" variant="outline" onClick={() => schedule.open(selected)}><CalendarClock /> Schedule</Button>
                  </>
                ) : null}
                {can("jobs.publish") && ["PUBLISHED", "EXPIRED", "SCHEDULED"].includes(selected.status) ? (
                  <Button size="sm" variant="ghost" loading={busy === "arc"} onClick={async () => { const r = await exec("arc", () => api.archiveJob(selected.id), "Archived."); if (r) { setSelected(r); list.reload(); } }}><Archive /> Archive</Button>
                ) : null}
                {selected.status === "PUBLISHED" ? <Button asChild size="sm" variant="ghost"><Link href={`/jobs/${selected.slug}`} target="_blank">View live</Link></Button> : null}
                {can("jobs.publish") ? (
                  <DeleteButton
                    what="post" name={selected.title} label="Delete"
                    onDelete={() => api.deleteJob(selected.id)} onDone={() => { setSelected(null); list.reload(); }}
                    note={selected.status === "PUBLISHED" ? "This post is live: it disappears from the Blog straight away. To keep it for reference, archive it instead." : undefined}
                  />
                ) : null}
              </div>
            </DrawerSection>
            <DrawerSection title="Summary"><p className="text-sm text-slate-700">{selected.summary ?? "—"}</p></DrawerSection>
            <DrawerSection title="Revision history" actions={<History className="size-4 text-slate-500" aria-hidden />}><Revisions load={() => api.jobRevisions(selected.id)} /></DrawerSection>
          </>
        ) : null}
      </Drawer>
      <FormDialog {...form.props} title={editing ? "Edit job update" : "New job update"} fields={fields} submitLabel={editing ? "Save changes" : "Create draft"} onSubmit={save} />
      <FormDialog
        {...schedule.props}
        title="Schedule publication"
        fields={[{ name: "publish_at", label: "Publish at (Nigeria time)", type: "datetime-local", required: true }]}
        submitLabel="Schedule"
        onSubmit={async (v) => {
          const at = new Date(fromNigeriaInput(String(v.publish_at)));
          if (at.getTime() <= Date.now()) return toast.error("Choose a time in the future."), false;
          const r = await exec("sched", () => api.publishJob(schedule.target!.id, at.toISOString()), `Scheduled for ${formatDateTime(at.toISOString())}.`);
          if (r) { setSelected(r); list.reload(); }
          return !!r;
        }}
      />
    </>
  );
}

// ================================================================================================ pages
export function PagesSection() {
  const { can } = useSession();
  const pages = useLoad(api.listPages, []);
  const [selected, setSelected] = React.useState<ContentPage | null>(null);
  const { exec, busy } = useAction();
  const form = useDialog<ContentPage | "new">();
  const editing = form.target && form.target !== "new" ? form.target : null;
  return (
    <>
      <AdminHeader title="Pages" description="Policy and information pages (terms, privacy, refunds…). HTML is sanitised by the server." actions={can("pages.manage") ? <Button onClick={() => form.open("new")}><Plus /> New page</Button> : null} />
      <DataTable
        caption="Pages"
        rows={pages.data}
        loading={pages.loading}
        error={pages.error}
        onRetry={pages.reload}
        onRowClick={setSelected}
        columns={[
          { header: "Title", cell: (p) => p.title },
          { header: "Slug", cell: (p) => <Mono>/{p.slug}</Mono> },
          { header: "Updated", cell: (p) => formatDateTime(p.updated_at) },
          { header: "Status", cell: (p) => <StatusPill status={p.status} /> },
        ]}
      />
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.title ?? ""}>
        {selected ? (
          <>
            <DrawerSection title="Page" actions={<StatusPill status={selected.status} />}>
              <div className="flex flex-wrap gap-2">
                {can("pages.manage") ? <Button size="sm" variant="outline" onClick={() => form.open(selected)}><Pencil /> Edit</Button> : null}
                {can("pages.publish") && selected.status !== "PUBLISHED" ? <Button size="sm" loading={busy === "pub"} onClick={async () => { const r = await exec("pub", () => api.publishPage(selected.id), "Published."); if (r) { setSelected(r); pages.reload(); } }}><Send /> Publish</Button> : null}
                {can("pages.publish") && selected.status === "PUBLISHED" ? <Button size="sm" variant="ghost" loading={busy === "arc"} onClick={async () => { const r = await exec("arc", () => api.archivePage(selected.id), "Archived."); if (r) { setSelected(r); pages.reload(); } }}><Archive /> Archive</Button> : null}
                {can("pages.publish") ? (
                  <DeleteButton
                    what="page" name={selected.title} label="Delete"
                    onDelete={() => api.deletePage(selected.id)} onDone={() => { setSelected(null); pages.reload(); }}
                    note={["terms", "privacy", "refunds", "refund-policy", "cookies"].includes(selected.slug) ? "This is a policy page. After deleting it, the website shows the built-in standard wording until you publish a new version." : undefined}
                  />
                ) : null}
              </div>
            </DrawerSection>
            <DrawerSection title="Preview">
              {/* Body is sanitised server-side (allow-listed tags only). */}
              <div className="prose-content max-h-96 overflow-auto rounded-md border border-border p-4" dangerouslySetInnerHTML={{ __html: selected.body ?? "" }} />
            </DrawerSection>
            <DrawerSection title="Revision history"><Revisions load={() => api.pageRevisions(selected.id)} /></DrawerSection>
          </>
        ) : null}
      </Drawer>
      <FormDialog
        {...form.props}
        title={editing ? `Edit ${editing.title}` : "New page"}
        fields={[
          { name: "title", label: "Title", required: true, minLength: 2, maxLength: 200, defaultValue: editing?.title },
          ...(editing ? [] : [{ name: "slug", label: "Slug", maxLength: 140, hint: "Lowercase words separated by hyphens, e.g. refund-policy. Leave empty to generate." } as FieldSpec]),
          { name: "body", label: "Body (HTML)", type: "textarea", maxLength: 100000, defaultValue: editing?.body },
          { name: "change_note", label: "Change note", maxLength: 300 },
        ]}
        submitLabel={editing ? "Save" : "Create draft"}
        onSubmit={async (v) => {
          if (v.slug && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(String(v.slug))) return toast.error("Use lowercase letters, numbers and single hyphens."), false;
          const r = await exec("save", () => (editing
            ? api.updatePage(editing.id, { title: String(v.title), body: String(v.body) || null, change_note: String(v.change_note) || null })
            : api.createPage({ title: String(v.title), slug: String(v.slug) || null, body: String(v.body) || null, change_note: String(v.change_note) || null })), "Saved.");
          if (r) { pages.reload(); if (editing) setSelected(r); }
          return !!r;
        }}
      />
    </>
  );
}
