"use client";

import { BadgeCheck, CheckCircle2, FilePlus2, Link2, Pencil, Plus, Settings2, ShieldOff, XCircle } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert, Badge, Field, Input } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { Letter, ReportReason } from "@/features/practice/types";
import { cn, formatDate, formatDateTime, fromNigeriaInput, humanize } from "@/lib/utils";
import {
  AdminHeader, DataTable, Drawer, DrawerSection, type FieldSpec, FilterSelect, FormDialog, type FormValues, KeyValues, Mono, Pager, SecurityNote, shortId,
  StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";
import * as api from "../practice-api";

// ------------------------------------------------------------------------------------------------ shared: subject names
type Subject = api.Coverage & { id: string };
interface Names { subjects: Subject[]; name: (exam: string, subject: string) => string; reload: () => void }
const NamesContext = React.createContext<Names>({ subjects: [], name: () => "", reload: () => undefined });
const useNames = () => React.useContext(NamesContext);
const key = (exam: string, subject: string) => `${exam}:${subject}`;
const split = (id: string) => { const [examination_id = "", subject_id = ""] = id.split(":"); return { examination_id, subject_id }; };
const useSubjectOptions = () => {
  const { subjects } = useNames();
  return React.useMemo(() => [...subjects].map((s) => ({ value: s.id, label: `${s.body} · ${s.subject}` })).sort((a, b) => a.label.localeCompare(b.label)), [subjects]);
};
/** List filters keep "exam:subject" in one field; the API takes the two ids. */
const bySubject = <F extends { subject?: string }>({ subject, ...rest }: F) => ({ ...rest, ...(subject ? split(subject) : {}) });

export function QuestionBankSection() {
  const load = useLoad(api.coverage, []);
  const { can } = useSession();
  const names = React.useMemo<Names>(() => {
    const subjects = (load.data ?? []).map((c) => ({ ...c, id: key(c.examination_id, c.subject_id) }));
    const byId = new Map(subjects.map((s) => [s.id, `${s.body} · ${s.subject}`]));
    return { subjects, name: (e, s) => byId.get(key(e, s)) ?? "Inactive subject", reload: load.reload };
  }, [load.data, load.reload]);
  return (
    <NamesContext.Provider value={names}>
      <AdminHeader title="Question bank" description="Questions for JAMB, WAEC and NECO practice. Candidates only see published questions whose answer has been checked." />
      <Tabs defaultValue="subjects">
        <TabsList aria-label="Question bank">
          <TabsTrigger value="subjects">Subjects</TabsTrigger>
          <TabsTrigger value="questions">Questions</TabsTrigger>
          {can("questions.review") ? <TabsTrigger value="reports">Reported</TabsTrigger> : null}
          <TabsTrigger value="papers">Past papers</TabsTrigger>
          <TabsTrigger value="sources">Sources and rights</TabsTrigger>
          <TabsTrigger value="jobs">AI activity</TabsTrigger>
        </TabsList>
        <TabsContent value="subjects" className="mt-6"><Subjects loading={load.loading} error={load.error} /></TabsContent>
        <TabsContent value="questions" className="mt-6"><Questions /></TabsContent>
        <TabsContent value="reports" className="mt-6"><Reports /></TabsContent>
        <TabsContent value="papers" className="mt-6"><Papers /></TabsContent>
        <TabsContent value="sources" className="mt-6"><Sources /></TabsContent>
        <TabsContent value="jobs" className="mt-6"><Jobs /></TabsContent>
      </Tabs>
    </NamesContext.Provider>
  );
}

// ------------------------------------------------------------------------------------------------ subjects
function Subjects({ loading, error }: { loading: boolean; error: unknown }) {
  const { subjects, reload } = useNames();
  const [body, setBody] = React.useState("");
  const [find, setFind] = React.useState("");
  const [open, setOpen] = React.useState<string | null>(null);
  const selected = subjects.find((s) => s.id === open);
  const rows = subjects.filter((s) => (!body || s.body === body) && s.subject.toLowerCase().includes(find.trim().toLowerCase()));
  return (
    <>
      <Toolbar>
        <Input type="search" aria-label="Find a subject" placeholder="Find a subject" value={find} onChange={(e) => setFind(e.target.value)} className="h-10 sm:max-w-xs" />
        <FilterSelect label="Examination" value={body} onChange={setBody} options={["JAMB", "WAEC", "NECO"].map((b) => ({ value: b, label: b }))} />
      </Toolbar>
      <DataTable
        caption="Subjects and how many questions they have"
        rows={rows}
        loading={loading}
        error={error}
        onRetry={reload}
        onRowClick={(s) => setOpen(s.id)}
        columns={[
          { header: "Subject", cell: (s) => `${s.body} · ${s.subject}` },
          { header: "Topics", align: "right", cell: (s) => s.topics },
          { header: "Published", align: "right", cell: (s) => <span className="tabular-nums">{s.published} of {s.bank_target}</span> },
          { header: "One session", align: "right", cell: (s) => `${s.session_size} questions` },
          { header: "Mock", cell: (s) => (s.ready ? <Badge tone="success">Open</Badge> : <Badge>Needs {s.session_size - s.published} more</Badge>) },
          { header: "AI writing", cell: (s) => (s.auto_generate ? <Badge tone="navy">On</Badge> : <Badge>Off</Badge>) },
        ]}
      />
      <Drawer open={!!selected} onClose={() => setOpen(null)} title={selected ? `${selected.body} · ${selected.subject}` : ""}>
        {selected ? <SubjectDetail key={selected.id} subject={selected} /> : null}
      </Drawer>
    </>
  );
}

function SubjectDetail({ subject }: { subject: Subject }) {
  const { reload } = useNames();
  const { can, user } = useSession();
  const owner = !!user?.roles.includes("super_admin");
  const topics = useLoad(() => api.topicCoverage(subject.examination_id, subject.subject_id), [subject.id]);
  const { exec, busy } = useAction();
  const settings = useDialog();
  const syllabus = useDialog();
  const outline = useDialog<api.TopicCoverage>();
  return (
    <>
      <DrawerSection title="Settings" actions={owner ? <Button size="sm" variant="outline" onClick={() => settings.open(true)}><Settings2 /> Change</Button> : undefined}>
        <KeyValues items={[
          ["Questions in one session", subject.session_size],
          ["Mock time", `${subject.mock_seconds_per_question} seconds a question (${Math.ceil((subject.session_size * subject.mock_seconds_per_question) / 60)} minutes)`],
          ["Published", `${subject.published} of ${subject.bank_target} wanted`],
          ["AI writing", subject.auto_generate ? "On" : "Off"],
        ]} />
        {!owner ? <p className="mt-3 text-xs text-slate-600">Only the super admin can change these.</p> : null}
      </DrawerSection>
      <DrawerSection title={`Topics (${topics.data?.length ?? "…"})`} actions={can("questions.review") ? <Button size="sm" variant="outline" onClick={() => syllabus.open(true)}><Link2 /> Add syllabus</Button> : undefined}>
        {topics.loading && !topics.data ? <p className="text-sm text-slate-600">Loading…</p>
          : topics.error ? <p className="text-sm text-red-700">Couldn't load the topics. <button type="button" className="underline" onClick={topics.reload}>Try again</button></p>
          : topics.data?.length ? (
            <ul className="divide-y divide-border">
              {topics.data.map((t) => (
                <li key={t.topic_id} className="py-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className={cn("font-medium", t.status === "ACTIVE" ? "text-navy-950" : "text-slate-500")}>{t.name}</p>
                    <span className="tabular-nums text-slate-600">{t.status === "ACTIVE" ? `${t.published} of ${t.target}` : "Not used"}</span>
                  </div>
                  <p className="mt-1 text-slate-600">{t.outline}</p>
                  {can("questions.review") ? (
                    <div className="mt-1 flex gap-1">
                      <Button size="sm" variant="ghost" onClick={() => outline.open(t)}><Pencil /> Edit outline</Button>
                      <Button size="sm" variant="ghost" loading={busy === t.topic_id}
                        onClick={async () => {
                          const status = t.status === "ACTIVE" ? "ARCHIVED" as const : "ACTIVE" as const;
                          await exec(t.topic_id, () => api.changeTopic(subject.examination_id, t.topic_id, { status }), status === "ACTIVE" ? "Topic is used again." : "No new questions will be written for this topic.");
                          topics.reload(); reload();
                        }}>{t.status === "ACTIVE" ? "Stop using" : "Use again"}</Button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-slate-600">No topics yet. Add the official syllabus and the AI will read its topics, or switch AI writing on.</p>}
      </DrawerSection>

      <FormDialog {...settings.props} title="Subject settings" submitLabel="Save"
        description="A new mock time applies to mocks started from now on. The website can take a minute to show changes."
        warning={<SecurityNote>With AI writing on, questions are written and checked by two different AI providers, and those that pass are published without a person reading them. It spends from the daily AI budget. Check a sample yourself.</SecurityNote>}
        fields={[
          { name: "session_size", label: "Questions in one session", type: "number", required: true, defaultValue: subject.session_size, hint: "5 to 100" },
          { name: "mock", label: "Mock seconds for each question", type: "number", required: true, defaultValue: subject.mock_seconds_per_question, hint: "15 to 300" },
          { name: "target", label: "Questions wanted in the bank", type: "number", required: true, defaultValue: subject.bank_target, hint: "At least one full session" },
          { name: "auto", label: "Let AI write questions for this subject", type: "checkbox", defaultValue: subject.auto_generate },
        ]}
        onSubmit={async (v) => {
          const ok = await exec("settings", async () => {
            await api.saveSetting(subject.examination_id, subject.subject_id, { session_size: Number(v.session_size), bank_target: Number(v.target), mock_seconds_per_question: Number(v.mock), auto_generate: !!v.auto });
            return true;
          }, "Settings saved.");
          if (!ok) return false;
          reload();
        }} />
      <FormDialog {...syllabus.props} title="Add a syllabus" submitLabel="Add" description="Use the examination body's own syllabus. The AI reads topic names from it; it never copies the text into questions."
        fields={[
          { name: "title", label: "Title", required: true, minLength: 3, maxLength: 240, defaultValue: `${subject.body} ${subject.subject} syllabus` },
          { name: "url", label: "Web address", required: true, maxLength: 500, hint: "A page or PDF, starting with https://" },
          { name: "text", label: "Syllabus text", type: "textarea", minLength: 100, maxLength: 60000, hint: "Paste it here only if the address can't be read automatically." },
        ]}
        onSubmit={async (v) => { if (!(await exec("syllabus", () => api.addReference({ examination_id: subject.examination_id, subject_id: subject.subject_id, title: String(v.title), url: String(v.url), ...(v.text ? { text: String(v.text) } : {}) }), "Syllabus added. Its topics appear after the AI has read it."))) return false; }} />
      <FormDialog {...outline.props} title={outline.target?.name ?? "Topic"} submitLabel="Save outline" description="The outline tells the AI what this topic covers."
        fields={[{ name: "outline", label: "Outline", type: "textarea", required: true, minLength: 10, maxLength: 800, defaultValue: outline.target?.outline }]}
        onSubmit={async (v) => {
          const ok = await exec("outline", async () => { await api.changeTopic(subject.examination_id, outline.target!.topic_id, { outline: String(v.outline) }); return true; }, "Outline saved.");
          if (!ok) return false;
          topics.reload();
        }} />
    </>
  );
}

// ------------------------------------------------------------------------------------------------ questions
const LETTERS: Letter[] = ["A", "B", "C", "D", "E"];
const contentFields = (d?: api.QuestionContent, fifth = false): FieldSpec[] => [
  { name: "passage", label: "Passage", type: "textarea", maxLength: 20000, defaultValue: d?.passage },
  { name: "stem", label: "Question", type: "textarea", required: true, maxLength: 5000, defaultValue: d?.stem },
  { name: "option_a", label: "Option A", required: true, maxLength: 1000, defaultValue: d?.option_a },
  { name: "option_b", label: "Option B", required: true, maxLength: 1000, defaultValue: d?.option_b },
  { name: "option_c", label: "Option C", required: true, maxLength: 1000, defaultValue: d?.option_c },
  { name: "option_d", label: "Option D", required: true, maxLength: 1000, defaultValue: d?.option_d },
  ...(fifth ? [{ name: "option_e", label: "Option E", maxLength: 1000, defaultValue: d?.option_e, hint: "Only if the real paper has five options" }] : []),
  { name: "correct_option", label: "Correct answer", type: "select", required: true, defaultValue: d?.correct_option ?? "A", options: LETTERS.slice(0, fifth ? 5 : 4).map((l) => ({ value: l, label: l })) },
  { name: "explanation", label: "Explanation", type: "textarea", required: true, maxLength: 10000, defaultValue: d?.explanation },
  { name: "difficulty", label: "Difficulty", type: "select", required: true, defaultValue: d?.difficulty ?? "MEDIUM", options: ["EASY", "MEDIUM", "HARD"].map((x) => ({ value: x, label: humanize(x) })) },
];
const text = (v: FormValues[string] | undefined) => (typeof v === "string" ? v : "");
const readContent = (v: FormValues): api.QuestionContent => ({
  passage: text(v.passage) || null, stem: text(v.stem), option_a: text(v.option_a), option_b: text(v.option_b), option_c: text(v.option_c), option_d: text(v.option_d),
  option_e: text(v.option_e) || null, correct_option: text(v.correct_option) as Letter, explanation: text(v.explanation), difficulty: text(v.difficulty) as api.QuestionContent["difficulty"],
});

function Questions() {
  const { name } = useNames();
  const { can } = useSession();
  const options = useSubjectOptions();
  const list = useList((q) => api.listQuestions(bySubject(q)), { subject: "", status: "", origin: "" });
  const [open, setOpen] = React.useState<string | null>(null);
  const add = useDialog<"PRACTICE" | "PAST">();
  const subject = list.filters.subject;
  return (
    <>
      <Toolbar>
        <FilterSelect label="Subject" value={subject} onChange={(v) => list.setFilter("subject", v)} options={options} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["DRAFT", "PUBLISHED", "WITHDRAWN"]} />
        <FilterSelect label="Kind" value={list.filters.origin} onChange={(v) => list.setFilter("origin", v)} options={[{ value: "PRACTICE", label: "Practice" }, { value: "PAST", label: "Past question" }]} />
        {can("questions.write") ? (
          <div className="flex gap-2 sm:ml-auto">
            <Button size="sm" variant="outline" disabled={!subject} onClick={() => add.open("PAST")}><FilePlus2 /> Past question</Button>
            <Button size="sm" disabled={!subject} onClick={() => add.open("PRACTICE")}><Plus /> Practice question</Button>
          </div>
        ) : null}
      </Toolbar>
      {can("questions.write") && !subject ? <p className="mb-3 text-sm text-slate-600">Choose a subject to add a question to it.</p> : null}
      <DataTable
        caption="Questions"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={(q) => setOpen(q.id)}
        empty="No questions match."
        columns={[
          { header: "Question", cell: (q) => <Mono>{shortId(q.id)}</Mono> },
          { header: "Subject", cell: (q) => name(q.examination_id, q.subject_id) },
          { header: "Kind", cell: (q) => (q.origin === "PAST" ? `Past question ${q.paper_number ?? ""}` : "Practice") },
          { header: "Written by", cell: (q) => (q.created_with === "AI" ? "AI" : "Staff") },
          { header: "Status", cell: (q) => <StatusPill status={q.status} /> },
          { header: "Added", cell: (q) => formatDate(q.created_at) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <QuestionDrawer id={open} onClose={() => setOpen(null)} onChanged={list.reload} />
      {add.target && subject ? <AddQuestion origin={add.target} subject={subject} onClose={add.close} onAdded={(id) => { list.reload(); setOpen(id); }} /> : null}
    </>
  );
}

function AddQuestion({ origin, subject, onClose, onAdded }: { origin: "PRACTICE" | "PAST"; subject: string; onClose: () => void; onAdded: (id: string) => void }) {
  const ids = split(subject);
  const { exec } = useAction();
  const load = useLoad(() => Promise.all([
    api.topicCoverage(ids.examination_id, ids.subject_id), api.listSources({ status: "APPROVED", page_size: 100 }), api.listPapers({ ...ids, page_size: 100 }),
  ]), [subject]);
  if (!load.data) return null;
  const [topics, sources, papers] = load.data;
  const usable = sources.items.filter((s) => origin === "PRACTICE" || s.licence !== "PREPZENTRA-ORIGINAL");
  const activePapers = papers.items.filter((p) => p.status === "ACTIVE");
  const missing = [
    !topics.length && "a topic (add the syllabus under Subjects)", !usable.length && "an approved source (under Sources and rights)",
    origin === "PAST" && !activePapers.length && "a past paper (under Past papers)",
  ].filter(Boolean);
  return (
    <FormDialog open onOpenChange={(o) => !o && onClose()} title={origin === "PAST" ? "Add a past question" : "Add a practice question"} submitLabel="Save draft"
      description={origin === "PAST" ? "Only a question copied from the real paper, under a licence that allows it." : "An original question. It will be shown as a practice question, never as a past question."}
      warning={missing.length ? <Alert tone="warning">This subject still needs {missing.join(" and ")}.</Alert> : undefined}
      fields={missing.length ? [] : [
        { name: "topic_id", label: "Topic", type: "select", required: true, defaultValue: topics[0]?.topic_id, options: topics.map((t) => ({ value: t.topic_id, label: t.name })) },
        { name: "source_id", label: "Source", type: "select", required: true, defaultValue: usable[0]?.id, options: usable.map((s) => ({ value: s.id, label: s.title })) },
        ...(origin === "PAST" ? [
          { name: "paper_id", label: "Paper", type: "select" as const, required: true, defaultValue: activePapers[0]?.id, options: activePapers.map((p) => ({ value: p.id, label: `${p.year} ${p.sitting}` })) },
          { name: "paper_number", label: "Question number in the paper", type: "number" as const, required: true },
        ] : []),
        ...contentFields(undefined, origin === "PAST"),
      ]}
      onSubmit={async (v) => {
        if (missing.length) return;
        const saved = await exec("add", () => api.createQuestion({
          ...ids, topic_id: v.topic_id, source_id: v.source_id, origin, content: readContent(v),
          ...(origin === "PAST" ? { paper_id: v.paper_id, paper_number: Number(v.paper_number) } : {}),
        }), "Draft saved. It needs a check before it can be published.");
        if (!saved) return false;
        onAdded(saved.id);
      }} />
  );
}

function QuestionDrawer({ id, onClose, onChanged }: { id: string | null; onClose: () => void; onChanged: () => void }) {
  return (
    <Drawer open={!!id} onClose={onClose} title="Question">
      {id ? <QuestionDetail key={id} id={id} onChanged={onChanged} /> : null}
    </Drawer>
  );
}

function QuestionDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { name } = useNames();
  const { can } = useSession();
  const load = useLoad(() => api.getBankQuestion(id), [id]);
  const { exec, busy } = useAction();
  const edit = useDialog();
  const withdraw = useDialog();
  const [checking, setChecking] = React.useState(false);
  const q = load.data;
  if (!q) return <p className="p-5 text-sm text-slate-600">{load.error ? "Couldn't load this question." : "Loading…"}</p>;
  const versions = [...q.versions].sort((a, b) => b.number - a.number);
  const v = versions[0]!;
  const checks = q.validations.filter((c) => c.version_id === v.id);
  const passed = checks.some((c) => c.passed);
  const live = q.published_version_id === v.id && q.status === "PUBLISHED";
  const changed = () => { setChecking(false); load.reload(); onChanged(); };
  return (
    <>
      <DrawerSection title={name(q.examination_id, q.subject_id)} actions={<StatusPill status={q.status} />}>
        <KeyValues items={[
          ["Kind", q.origin === "PAST" ? `Past question ${q.paper_number ?? ""}` : "Practice question"],
          ["Written by", q.created_with === "AI" ? `AI${v.ai_provider ? ` (${v.ai_provider} ${v.ai_model ?? ""})` : ""}` : "Staff"],
          ["Version", `${v.number}${q.status === "PUBLISHED" && !live ? " (an earlier version is live)" : ""}`], ["Difficulty", humanize(v.difficulty)],
        ]} />
      </DrawerSection>
      {checking ? <CheckForm question={q} version={v} onDone={changed} onCancel={() => setChecking(false)} /> : (
        <>
          <DrawerSection title="Question"><Content version={v} showAnswer /></DrawerSection>
          <DrawerSection title="Actions">
            <div className="flex flex-wrap gap-2">
              {can("questions.review") && !live ? <Button size="sm" variant={passed ? "outline" : "primary"} onClick={() => setChecking(true)}><BadgeCheck /> Check the answer</Button> : null}
              {can("questions.review") && passed && !live ? <Button size="sm" loading={busy === "publish"} onClick={async () => { if (await exec("publish", () => api.publishQuestion(q.id, v.number), "Question published.")) changed(); }}><CheckCircle2 /> Publish</Button> : null}
              {can("questions.write") ? <Button size="sm" variant="outline" onClick={() => edit.open(true)}><Pencil /> Correct it</Button> : null}
              {can("questions.review") && q.status === "PUBLISHED" ? <Button size="sm" variant="outline" className="text-red-700" onClick={() => withdraw.open(true)}><XCircle /> Withdraw</Button> : null}
            </div>
            {!passed && !live ? <p className="mt-3 text-sm text-slate-600">It can be published once somebody other than its author has answered it correctly.</p> : null}
          </DrawerSection>
          <DrawerSection title="Checks on this version">
            {checks.length ? (
              <ul className="space-y-2 text-sm">
                {checks.map((c) => (
                  <li key={c.id}>
                    <span className="flex items-center justify-between gap-3"><span>{c.method === "AI" ? `AI (${c.ai_provider ?? "unknown"})` : "Staff"} answered {c.chosen_option ?? "nothing"} · {formatDateTime(c.created_at)}</span><Badge tone={c.passed ? "success" : "danger"}>{c.passed ? "Passed" : "Failed"}</Badge></span>
                    {c.notes ? <span className="mt-0.5 block text-slate-600">{c.notes}</span> : null}
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-600">Not checked yet.</p>}
          </DrawerSection>
        </>
      )}
      <FormDialog {...edit.props} title="Correct this question" submitLabel="Save new version" description="This saves a new version that must be checked before it goes live. The current one stays live until then, and running sessions don't change."
        fields={contentFields(v, q.origin === "PAST")}
        onSubmit={async (values) => { if (!(await exec("edit", () => api.addVersion(q.id, readContent(values)), "New version saved. Check it, then publish it."))) return false; changed(); }} />
      <FormDialog {...withdraw.props} title="Withdraw this question?" submitLabel="Withdraw" tone="destructive" description="Candidates stop seeing it at once, including in sessions they have open."
        fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 500 }]}
        onSubmit={async (values) => { if (!(await exec("withdraw", () => api.withdrawQuestion(q.id, String(values.reason)), "Question withdrawn."))) return false; changed(); }} />
    </>
  );
}

const optionsOf = (v: api.QuestionContent) => LETTERS.map((l) => ({ label: l, text: v[`option_${l.toLowerCase()}` as "option_a"] as string | null })).filter((o) => o.text);

function Content({ version: v, showAnswer }: { version: api.QuestionContent; showAnswer?: boolean }) {
  return (
    <div className="space-y-3 text-sm text-navy-950">
      {v.passage ? <p className="max-h-60 overflow-y-auto whitespace-pre-line rounded-md border border-border bg-slate-50 p-3">{v.passage}</p> : null}
      <p className="whitespace-pre-line text-base">{v.stem}</p>
      <ul className="space-y-1.5">
        {optionsOf(v).map((o) => (
          <li key={o.label} className={cn("flex gap-2 rounded-md border px-3 py-2", showAnswer && o.label === v.correct_option ? "border-emerald-600 bg-emerald-50" : "border-border")}>
            <b>{o.label}.</b> <span className="flex-1 whitespace-pre-line">{o.text}</span>{showAnswer && o.label === v.correct_option ? <span className="font-semibold text-emerald-800">Correct</span> : null}
          </li>
        ))}
      </ul>
      {showAnswer ? <div><p className="font-semibold">Explanation</p><p className="mt-1 whitespace-pre-line text-slate-700">{v.explanation}</p></div> : null}
    </div>
  );
}

/** The checker commits to an answer first; only then are the stored answer and explanation shown. */
function CheckForm({ question, version: v, onDone, onCancel }: { question: api.BankQuestionDetail; version: api.QuestionVersion; onDone: () => void; onCancel: () => void }) {
  const [answer, setAnswer] = React.useState<Letter | null>(null);
  const [locked, setLocked] = React.useState(false);
  const [single, setSingle] = React.useState(false);
  const [explained, setExplained] = React.useState(false);
  const [notes, setNotes] = React.useState("");
  const { exec, busy } = useAction();
  return (
    <DrawerSection title="Check the answer">
      <p className="mb-3 text-sm text-slate-600">Work it out yourself first. The stored answer appears after you lock yours in.</p>
      {v.passage ? <p className="mb-3 max-h-60 overflow-y-auto whitespace-pre-line rounded-md border border-border bg-slate-50 p-3 text-sm">{v.passage}</p> : null}
      <fieldset disabled={locked}>
        <legend className="whitespace-pre-line text-base text-navy-950">{v.stem}</legend>
        <div className="mt-3 space-y-1.5">
          {optionsOf(v).map((o) => (
            <label key={o.label} className={cn("flex gap-2 rounded-md border px-3 py-2 text-sm", answer === o.label ? "border-navy-900 bg-navy-50" : "border-border", !locked && "cursor-pointer")}>
              <input type="radio" name="check" checked={answer === o.label} onChange={() => setAnswer(o.label)} className="mt-0.5" /> <b>{o.label}.</b> <span className="whitespace-pre-line">{o.text}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {!locked ? (
        <div className="mt-4 flex gap-2"><Button size="sm" disabled={!answer} onClick={() => setLocked(true)}>Lock in my answer</Button><Button size="sm" variant="ghost" onClick={onCancel}>Cancel</Button></div>
      ) : (
        <div className="mt-4 space-y-4">
          <Alert tone={answer === v.correct_option ? "success" : "danger"} title={answer === v.correct_option ? `You agree with the stored answer, ${v.correct_option}` : `The stored answer is ${v.correct_option}, not ${answer}`}>
            <p className="whitespace-pre-line">{v.explanation}</p>
          </Alert>
          <label className="flex items-start gap-2.5 text-sm"><input type="checkbox" className="mt-0.5" checked={single} onChange={(e) => setSingle(e.target.checked)} /> Exactly one option is right</label>
          <label className="flex items-start gap-2.5 text-sm"><input type="checkbox" className="mt-0.5" checked={explained} onChange={(e) => setExplained(e.target.checked)} /> The explanation is correct</label>
          <Field id="check-notes" label="Notes (optional)"><Input id="check-notes" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          <Button size="sm" loading={busy === "check"} onClick={async () => {
            const c = await exec("check", () => api.validateQuestion(question.id, { version: v.number, chosen_option: answer!, single_answer: single, explanation_correct: explained, notes: notes.trim() || null }), "Check recorded.");
            if (c) onDone();
          }}>Record this check</Button>
        </div>
      )}
    </DrawerSection>
  );
}

// ------------------------------------------------------------------------------------------------ reports from candidates
const REASONS: Record<ReportReason, string> = {
  WRONG_ANSWER: "Wrong answer", WRONG_EXPLANATION: "Wrong explanation", UNCLEAR: "Unclear", OFF_SYLLABUS: "Not in the syllabus", OTHER: "Other",
};

function Reports() {
  const list = useList((q) => api.listReports(q), { status: "OPEN" });
  const { exec } = useAction();
  const [question, setQuestion] = React.useState<string | null>(null);
  const resolve = useDialog<{ report: api.QuestionReport; status: "UPHELD" | "DISMISSED" }>();
  const upheld = resolve.target?.status === "UPHELD";
  return (
    <>
      <p className="mb-3 text-sm text-slate-600">Accepting a report does not change the question. Open the question to correct or withdraw it.</p>
      <Toolbar>
        {/* No "all": the server lists open reports unless told otherwise. */}
        <div className="flex gap-1" role="group" aria-label="Status">
          {([["OPEN", "Open"], ["UPHELD", "Accepted"], ["DISMISSED", "Dismissed"]] as const).map(([value, label]) => <Button key={value} size="sm" variant={list.filters.status === value ? "navy" : "outline"} aria-pressed={list.filters.status === value} onClick={() => list.setFilter("status", value)}>{label}</Button>)}
        </div>
      </Toolbar>
      <DataTable
        caption="Questions reported by candidates"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        empty="No reports here."
        columns={[
          { header: "Problem", cell: (r) => REASONS[r.reason] },
          { header: "Details", cell: (r) => <span className="line-clamp-3 max-w-sm whitespace-pre-line">{r.details ?? "—"}{r.resolution_note ? `\nOur note: ${r.resolution_note}` : ""}</span> },
          { header: "Reported", cell: (r) => formatDateTime(r.created_at) },
          { header: "Actions", srHeader: true, align: "right", cell: (r) => (
            <span className="inline-flex gap-1">
              <Button size="sm" variant="outline" onClick={() => setQuestion(r.question_id)}>Open question</Button>
              {r.status === "OPEN" ? <><Button size="sm" variant="ghost" onClick={() => resolve.open({ report: r, status: "UPHELD" })}>Accept</Button><Button size="sm" variant="ghost" onClick={() => resolve.open({ report: r, status: "DISMISSED" })}>Dismiss</Button></> : null}
            </span>
          ) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <QuestionDrawer id={question} onClose={() => setQuestion(null)} onChanged={list.reload} />
      <FormDialog {...resolve.props} title={upheld ? "Accept this report?" : "Dismiss this report?"} submitLabel={upheld ? "Accept" : "Dismiss"} description={upheld ? "The candidate was right. Correct or withdraw the question as well." : "The question is fine as it is."}
        fields={[{ name: "note", label: "Note for the record", type: "textarea", required: true, minLength: 3, maxLength: 500 }]}
        onSubmit={async (v) => { if (!(await exec("resolve", () => api.resolveReport(resolve.target!.report.id, resolve.target!.status, String(v.note)), "Report closed."))) return false; list.reload(); }} />
    </>
  );
}

// ------------------------------------------------------------------------------------------------ papers
function Papers() {
  const { name } = useNames();
  const { can } = useSession();
  const options = useSubjectOptions();
  const list = useList((q) => api.listPapers(bySubject(q)), { subject: "" });
  const { exec, busy } = useAction();
  const add = useDialog();
  return (
    <>
      <Toolbar>
        <FilterSelect label="Subject" value={list.filters.subject} onChange={(v) => list.setFilter("subject", v)} options={options} />
        {can("questions.write") ? <Button size="sm" className="sm:ml-auto" onClick={() => add.open(true)}><Plus /> Add paper</Button> : null}
      </Toolbar>
      <DataTable
        caption="Past papers"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        empty="No past papers yet. Add one only when we have the right to publish its questions."
        columns={[
          { header: "Subject", cell: (p) => name(p.examination_id, p.subject_id) },
          { header: "Year", cell: (p) => p.year },
          { header: "Sitting", cell: (p) => p.sitting },
          { header: "Status", cell: (p) => <StatusPill status={p.status} /> },
          { header: "Actions", srHeader: true, align: "right", cell: (p) => (can("questions.review") ? <Button size="sm" variant="ghost" loading={busy === p.id} onClick={async () => { await exec(p.id, () => api.setPaperStatus(p.id, p.status === "ACTIVE" ? "ARCHIVED" : "ACTIVE"), "Paper updated."); list.reload(); }}>{p.status === "ACTIVE" ? "Archive" : "Restore"}</Button> : null) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <FormDialog {...add.props} title="Add a past paper" submitLabel="Add paper" description="This records that the paper exists. Its questions are added afterwards."
        fields={[
          { name: "subject", label: "Subject", type: "select", required: true, defaultValue: list.filters.subject || options[0]?.value, options },
          { name: "year", label: "Year", type: "number", required: true },
          { name: "sitting", label: "Sitting", required: true, maxLength: 40, defaultValue: "MAIN", hint: "Capital letters and numbers, e.g. MAIN, MAY-JUNE or NOV-DEC" },
        ]}
        onSubmit={async (v) => { if (!(await exec("paper", () => api.createPaper({ ...split(String(v.subject)), year: Number(v.year), sitting: String(v.sitting) }), "Paper added."))) return false; list.reload(); }} />
    </>
  );
}

// ------------------------------------------------------------------------------------------------ sources
const LICENCES = [
  { value: "PREPZENTRA-ORIGINAL", label: "Our own original work" }, { value: "WRITTEN-PERMISSION", label: "Written permission from the owner" },
  { value: "PUBLIC-DOMAIN", label: "Public domain" }, { value: "CC0-1.0", label: "CC0 1.0" }, { value: "CC-BY-4.0", label: "CC BY 4.0" }, { value: "CC-BY-3.0", label: "CC BY 3.0" },
  { value: "CC-BY-SA-4.0", label: "CC BY-SA 4.0" }, { value: "CC-BY-SA-3.0", label: "CC BY-SA 3.0" },
];

function Sources() {
  const { can } = useSession();
  const list = useList((q) => api.listSources(q), { status: "" });
  const { exec, busy } = useAction();
  const add = useDialog();
  const withdraw = useDialog<api.Source>();
  return (
    <>
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["DRAFT", "APPROVED", "WITHDRAWN"]} />
        {can("questions.write") ? <Button size="sm" className="sm:ml-auto" onClick={() => add.open(true)}><Plus /> Add source</Button> : null}
      </Toolbar>
      <DataTable
        caption="Question sources and the right to use them"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        empty="No sources yet. Every question needs one."
        columns={[
          { header: "Source", cell: (s) => <span><span className="block font-medium">{s.title}</span><span className="text-xs text-slate-600">{s.rights_holder}</span></span> },
          { header: "Right to use", cell: (s) => <span>{LICENCES.find((l) => l.value === s.licence)?.label ?? s.licence}{s.valid_until ? <span className="block text-xs text-slate-600">until {formatDate(s.valid_until)}</span> : null}{s.evidence_reference ? <span className="block text-xs text-slate-600">Filed: {s.evidence_reference}</span> : null}</span> },
          { header: "Link", cell: (s) => (s.source_url ? <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="underline">Open</a> : "—") },
          { header: "Status", cell: (s) => <StatusPill status={s.status} /> },
          { header: "Actions", srHeader: true, align: "right", cell: (s) => (!can("questions.review") ? null : s.status === "DRAFT" ? <Button size="sm" loading={busy === s.id} onClick={async () => { await exec(s.id, () => api.approveSource(s.id), "Source approved."); list.reload(); }}><BadgeCheck /> Approve</Button> : s.status === "APPROVED" ? <Button size="sm" variant="ghost" className="text-red-700" onClick={() => withdraw.open(s)}><ShieldOff /> Withdraw</Button> : null) },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <FormDialog {...add.props} title="Add a source" submitLabel="Save draft" description="The licence must allow us to sell access. A paper that is free to read online is not enough."
        fields={[
          { name: "title", label: "Title", required: true, maxLength: 240 },
          { name: "rights_holder", label: "Who owns it", required: true, maxLength: 200 },
          { name: "licence", label: "Right to use", type: "select", required: true, defaultValue: LICENCES[0]!.value, options: LICENCES },
          { name: "source_url", label: "Web address", maxLength: 500, hint: "Needed for an open licence" },
          { name: "attribution", label: "Credit line", maxLength: 500, hint: "Needed for an open licence. Candidates see it under the question." },
          { name: "evidence_reference", label: "Where the permission is filed", maxLength: 240, hint: "Needed for written permission" },
          { name: "valid_until", label: "Permission ends", type: "datetime-local", hint: "Only for written permission that expires" },
        ]}
        onSubmit={async (v) => {
          const saved = await exec("source", () => api.createSource({
            title: v.title, rights_holder: v.rights_holder, licence: v.licence, source_url: v.source_url || null, attribution: v.attribution || null,
            evidence_reference: v.evidence_reference || null, valid_until: v.valid_until ? fromNigeriaInput(String(v.valid_until)) : null,
          }), "Source saved as a draft. Approve it before using it.");
          if (!saved) return false;
          list.reload();
        }} />
      <FormDialog {...withdraw.props} title="Withdraw this source?" submitLabel="Withdraw source" tone="destructive" description="Every question from this source disappears from practice at once. This can't be undone."
        fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 500 }]}
        onSubmit={async (v) => { if (!(await exec("withdraw", () => api.withdrawSource(withdraw.target!.id, String(v.reason)), "Source withdrawn."))) return false; list.reload(); }} />
    </>
  );
}

// ------------------------------------------------------------------------------------------------ AI activity
function Jobs() {
  const { name } = useNames();
  const list = useList((q) => api.listJobs(q), { status: "" });
  const references = useList((q) => api.listReferences(q), {}, 10);
  return (
    <div className="space-y-8">
      <section>
        <h2 className="mb-3 font-semibold text-navy-950">Work done by AI</h2>
        <Toolbar><FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["QUEUED", "RUNNING", "DONE", "FAILED"]} /></Toolbar>
        <DataTable
          caption="AI question work"
          rows={list.data?.items}
          loading={list.loading}
          error={list.error}
          onRetry={list.reload}
          empty="No AI work yet. The super admin switches it on for each subject."
          columns={[
            { header: "Subject", cell: (j) => name(j.examination_id, j.subject_id) },
            { header: "Work", cell: (j) => (j.kind === "RESEARCH" ? "Reading the syllabus" : "Writing questions") },
            { header: "Published", align: "right", cell: (j) => (j.kind === "GENERATE" ? `${j.published} of ${j.requested}` : "—") },
            { header: "Refused", align: "right", cell: (j) => (j.kind === "GENERATE" ? j.discarded : "—") },
            { header: "Cost (US$)", align: "right", cell: (j) => <span className="tabular-nums">{Number(j.cost_usd).toFixed(3)}</span> },
            { header: "Status", cell: (j) => <span><StatusPill status={j.status} />{j.error_message ? <span className="mt-1 block max-w-xs text-xs text-slate-600">{j.error_message}</span> : null}</span> },
            { header: "Started", cell: (j) => formatDateTime(j.created_at) },
          ]}
        />
        {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      </section>
      <section>
        <h2 className="mb-3 font-semibold text-navy-950">Syllabuses</h2>
        <DataTable
          caption="Syllabuses the AI reads"
          rows={references.data?.items}
          loading={references.loading}
          error={references.error}
          onRetry={references.reload}
          empty="No syllabuses added yet."
          columns={[
            { header: "Syllabus", cell: (r) => <a href={r.url} target="_blank" rel="noopener noreferrer" className="underline">{r.title}</a> },
            { header: "Subject", cell: (r) => name(r.examination_id, r.subject_id) },
            { header: "Status", cell: (r) => <StatusPill status={r.status} /> },
            { header: "Added", cell: (r) => formatDate(r.created_at) },
          ]}
        />
        {references.data ? <Pager page={references.page} pageSize={references.pageSize} total={references.data.total} onPage={references.setPage} /> : null}
      </section>
    </div>
  );
}
