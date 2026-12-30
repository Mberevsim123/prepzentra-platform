"use client";

import { Bookmark, BookOpenCheck, FileText, Lock, PlayCircle, RotateCcw, Timer, Trash2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { Breadcrumbs, EmptyState, ErrorState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Card, Field, Select, Skeleton } from "@/components/ui/primitives";
import { useAsync } from "@/features/account/use-async";
import { RequireAuth } from "@/features/auth/require-auth";
import { ApiError } from "@/lib/api/client";
import { cn, humanize } from "@/lib/utils";
import { examAccess, getCatalogue, listBookmarks, listSessions, setBookmark, startSession, subjectChoices, topicProgress } from "../api";
import { examPath, PLANS_PATH, sessionPath } from "../exams";
import type { CatalogueSubject, Difficulty, PaperChoice, SessionInput } from "../types";
import { ProgressBars } from "./progress-bars";

type Kind = "LEARN" | "MOCK" | "PAPER" | "MISTAKES" | "BOOKMARKS";

export function SetupView({ examId, subjectId }: { examId: string; subjectId: string }) {
  return (
    <RequireAuth>
      <Setup examId={examId} subjectId={subjectId} />
    </RequireAuth>
  );
}

function Setup({ examId, subjectId }: { examId: string; subjectId: string }) {
  const load = useAsync(async () => {
    const [catalogue, access, choices, open, progress] = await Promise.all([
      getCatalogue(), examAccess(), subjectChoices(examId, subjectId),
      listSessions({ examination_id: examId, status: "ACTIVE", page_size: 50 }), topicProgress(examId, subjectId),
    ]);
    const exam = catalogue.find((e) => e.examination_id === examId);
    const subject = exam?.subjects.find((s) => s.subject_id === subjectId);
    if (!exam || !subject) throw new ApiError(404, "NOT_FOUND", "This subject is not available.");
    return {
      exam, subject, choices, progress,
      access: access.find((a) => a.examination_id === examId)?.has_access ?? false,
      open: open.items.find((s) => s.subject_id === subjectId) ?? null,
    };
  }, [examId, subjectId]);

  if (load.loading)
    return (
      <div className="space-y-4" aria-busy="true" aria-label="Loading">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  if (load.error || !load.data) {
    const missing = load.error instanceof ApiError && (load.error.status === 404 || load.error.status === 422);
    return (
      <ErrorState
        title={missing ? "This subject is not available" : "We couldn't load this subject"}
        description={missing ? "It may have been removed. Please choose another subject." : "Check your connection and try again."}
        action={missing ? <Button asChild variant="outline"><Link href="/">Go to the home page</Link></Button> : <Button variant="outline" onClick={load.retry}>Try again</Button>}
      />
    );
  }
  const { exam, subject, choices, access, open, progress } = load.data;

  return (
    <>
      <Breadcrumbs items={[{ label: "Home", href: "/" }, { label: exam.body, href: examPath(exam.body) }, { label: subject.name }]} />
      <h1 className="mt-3 text-2xl font-bold text-navy-950 sm:text-3xl">{exam.body} {subject.name}</h1>
      <div className="mt-6 grid gap-8 lg:grid-cols-[1fr_20rem] lg:items-start">
        <div className="min-w-0 space-y-6">
          {!access ? (
            <EmptyState
              icon={Lock}
              title={`Subscribe to practise ${exam.body} ${subject.name}`}
              description={`One subscription opens every ${exam.body} subject that has questions. Your past scores stay here even when a subscription ends.`}
              action={<Button asChild><Link href={`${PLANS_PATH}?exam=${exam.body}`}>See plans</Link></Button>}
            />
          ) : open ? (
            <Card className="p-6">
              <h2 className="text-lg font-semibold text-navy-950">You have an unfinished {open.mode === "MOCK" ? "mock examination" : "session"}</h2>
              <p className="mt-1 text-sm text-slate-600">
                {open.mode === "MOCK" ? "The clock is still running." : "Carry on where you stopped."} Finish it before you start another in this subject.
              </p>
              <Button asChild className="mt-4"><Link href={sessionPath(open.id)}><PlayCircle /> Continue</Link></Button>
            </Card>
          ) : !subject.has_questions ? (
            <EmptyState icon={BookOpenCheck} title="Questions are being prepared" description={`${exam.body} ${subject.name} is not open for practice yet. Please choose another subject for now.`} action={<Button asChild variant="outline"><Link href={examPath(exam.body)}>All {exam.body} subjects</Link></Button>} />
          ) : (
            <StartForm examId={examId} subject={subject} topics={choices.topics} papers={choices.papers} onStale={load.retry} />
          )}
        </div>
        <aside aria-labelledby="progress-heading">
          <Card className="p-5">
            <h2 id="progress-heading" className="text-base font-semibold text-navy-950">Your progress by topic</h2>
            {progress.length ? <ProgressBars rows={progress} className="mt-4" /> : <p className="mt-2 text-sm text-slate-600">Your score in each topic appears here after your first answers.</p>}
          </Card>
        </aside>
      </div>
    </>
  );
}

function StartForm({ examId, subject, topics, papers, onStale }: {
  examId: string; subject: CatalogueSubject; topics: { topic_id: string; name: string; available: number }[]; papers: PaperChoice[]; onStale: () => void;
}) {
  const router = useRouter();
  const [kind, setKind] = React.useState<Kind>("LEARN");
  const [chosenTopics, setChosenTopics] = React.useState<Set<string>>(new Set());
  const [difficulty, setDifficulty] = React.useState<Difficulty | "">("");
  const [size, setSize] = React.useState(String(Math.min(20, subject.session_size)));
  const [paper, setPaper] = React.useState(papers[0]?.paper_id ?? "");
  const [timed, setTimed] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const kinds: { value: Kind; icon: LucideIcon; title: string; body: string; disabled?: boolean }[] = [
    { value: "LEARN", icon: BookOpenCheck, title: "Practise", body: "See the answer and explanation after each question. No time limit." },
    {
      value: "MOCK", icon: Timer, title: "Mock examination", disabled: !subject.ready,
      body: subject.ready ? `${subject.session_size} questions in ${subject.mock_minutes} minutes. Answers are shown at the end.` : "Opens when this subject has enough questions for a full mock.",
    },
    {
      value: "PAPER", icon: FileText, title: "Past paper", disabled: !papers.length,
      body: papers.length ? "A whole paper from one year, in its original order." : "No past paper yet. We add one only when we have the right to publish it.",
    },
    { value: "MISTAKES", icon: RotateCcw, title: "Fix my mistakes", body: "Questions you last answered wrongly." },
    { value: "BOOKMARKS", icon: Bookmark, title: "My bookmarks", body: "Questions you saved." },
  ];
  const sizes = [...new Set([10, 20, 30, subject.session_size])].filter((n) => n <= subject.session_size).sort((a, b) => a - b);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    const input: SessionInput = { examination_id: examId, subject_id: subject.subject_id, mode: "LEARNING" };
    if (kind === "MOCK") input.mode = "MOCK";
    else if (kind === "PAPER") Object.assign(input, { paper_id: paper, mode: timed ? "MOCK" : "LEARNING" });
    else {
      input.size = Number(size);
      if (kind === "MISTAKES") input.choose_from = "INCORRECT";
      if (kind === "BOOKMARKS") input.choose_from = "BOOKMARKED";
      if (kind === "LEARN") {
        if (chosenTopics.size) input.topic_ids = [...chosenTopics];
        if (difficulty) input.difficulty = difficulty;
      }
    }
    setBusy(true);
    setError(null);
    try {
      router.push(sessionPath((await startSession(input)).id));
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      const existing = (err?.details as { session_id?: string } | null)?.session_id;
      if (err?.code === "SESSION_IN_PROGRESS" && existing) return router.push(sessionPath(existing));
      if (err?.code === "SUBSCRIPTION_REQUIRED") onStale();
      setError(
        err?.code === "NO_QUESTIONS" && kind === "MISTAKES" ? "You have no wrong answers to go over in this subject."
        : err?.code === "NO_QUESTIONS" && kind === "BOOKMARKS" ? "You have no bookmarked questions in this subject."
        : (err?.message ?? "We couldn't start your session. Please try again."),
      );
      setBusy(false);
    }
  }

  const toggleTopic = (id: string) =>
    setChosenTopics((cur) => {
      const next = new Set(cur);
      if (!next.delete(id)) next.add(id);
      return next;
    });

  return (
    <form onSubmit={start} className="space-y-6">
      <fieldset>
        <legend className="mb-3 text-lg font-semibold text-navy-950">What would you like to do?</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {kinds.map(({ value, icon: Icon, title, body, disabled }) => (
            <label
              key={value}
              className={cn(
                "flex gap-3 rounded-lg border p-4 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
                kind === value ? "border-emerald-700 bg-emerald-50" : "border-border bg-white",
                disabled ? "cursor-not-allowed bg-slate-50" : "cursor-pointer hover:border-slate-400",
              )}
            >
              <input type="radio" name="kind" value={value} checked={kind === value} disabled={disabled} onChange={() => { setKind(value); setError(null); }} className="sr-only" />
              <Icon className={cn("mt-0.5 size-5 shrink-0", disabled ? "text-slate-400" : "text-emerald-700")} aria-hidden />
              <span>
                <span className={cn("block font-semibold", disabled ? "text-slate-600" : "text-navy-950")}>{title}</span>
                <span className="mt-0.5 block text-sm text-slate-600">{body}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {kind === "LEARN" ? (
        <>
          {topics.length ? (
            <fieldset>
              <legend className="text-sm font-medium text-navy-900">Topics</legend>
              <p className="mb-2 mt-0.5 text-sm text-slate-600">Choose one or more, or leave them all blank for a mix of every topic.</p>
              <div className="flex max-h-64 flex-wrap gap-2 overflow-y-auto p-0.5">
                {topics.map((t) => (
                  <label key={t.topic_id} className={cn("cursor-pointer rounded-full border px-3.5 py-1.5 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring", chosenTopics.has(t.topic_id) ? "border-emerald-700 bg-emerald-700 text-white" : "border-slate-300 bg-white text-navy-900 hover:border-slate-400")}>
                    <input type="checkbox" className="sr-only" checked={chosenTopics.has(t.topic_id)} onChange={() => toggleTopic(t.topic_id)} />
                    {t.name}
                  </label>
                ))}
              </div>
            </fieldset>
          ) : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <SizeField value={size} onChange={setSize} sizes={sizes} />
            <Field id="difficulty" label="Difficulty">
              <Select id="difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value as Difficulty | "")}>
                <option value="">Any</option>
                {(["EASY", "MEDIUM", "HARD"] as const).map((d) => <option key={d} value={d}>{humanize(d)}</option>)}
              </Select>
            </Field>
          </div>
        </>
      ) : null}
      {kind === "MISTAKES" || kind === "BOOKMARKS" ? <div className="max-w-xs"><SizeField value={size} onChange={setSize} sizes={sizes} /></div> : null}
      {kind === "BOOKMARKS" ? <Bookmarks examId={examId} subjectId={subject.subject_id} /> : null}
      {kind === "PAPER" ? (
        <div className="max-w-sm space-y-4">
          <Field id="paper" label="Paper">
            <Select id="paper" value={paper} onChange={(e) => setPaper(e.target.value)}>
              {papers.map((p) => <option key={p.paper_id} value={p.paper_id}>{p.year}{p.sitting === "MAIN" ? "" : ` (${humanize(p.sitting.replace(/-/g, "_"))})`} · {p.available} questions</option>)}
            </Select>
          </Field>
          <label className="flex items-start gap-2.5 text-sm text-slate-700">
            <input type="checkbox" checked={timed} onChange={(e) => setTimed(e.target.checked)} className="mt-0.5 size-4 accent-emerald-700" />
            <span>Time it like the real examination, and show answers only at the end</span>
          </label>
        </div>
      ) : null}

      {error ? <Alert tone="danger" role="alert">{error}</Alert> : null}
      <div className="sticky bottom-0 z-10 -mx-4 border-t border-border bg-white px-4 py-3 sm:static sm:mx-0 sm:border-0 sm:p-0">
        <Button type="submit" size="lg" className="w-full sm:w-auto" loading={busy} disabled={kind === "PAPER" && !paper}>
          {kind === "MOCK" || (kind === "PAPER" && timed) ? "Start the clock" : "Start"}
        </Button>
      </div>
    </form>
  );
}

function SizeField({ value, onChange, sizes }: { value: string; onChange: (v: string) => void; sizes: number[] }) {
  return (
    <Field id="size" label="Number of questions">
      <Select id="size" value={value} onChange={(e) => onChange(e.target.value)}>
        {sizes.map((n) => <option key={n} value={n}>Up to {n}</option>)}
      </Select>
    </Field>
  );
}

function Bookmarks({ examId, subjectId }: { examId: string; subjectId: string }) {
  const [page, setPage] = React.useState(1);
  const list = useAsync(() => listBookmarks(examId, subjectId, page), [examId, subjectId, page]);
  if (list.loading && !list.data) return <Skeleton className="h-24 w-full" />;
  if (list.error || !list.data) return <p className="text-sm text-slate-600">We couldn't load your bookmarks.</p>;
  if (!list.data.total) return <p className="text-sm text-slate-600">You have no bookmarks in this subject. Use “Bookmark” on any question to save it.</p>;
  const pages = Math.ceil(list.data.total / list.data.page_size);
  return (
    <Card>
      <ul className="divide-y divide-border">
        {list.data.items.map((b) => (
          <li key={b.question_id} className="flex items-start gap-3 px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="line-clamp-2 text-sm text-navy-950">{b.stem}</p>
              <p className="mt-0.5 text-xs text-slate-600">{b.topic}</p>
            </div>
            <Button type="button" variant="ghost" size="sm" aria-label={`Remove bookmark: ${b.stem.slice(0, 60)}`}
              onClick={() => setBookmark(b.question_id, false).then(list.retry, () => toast.error("We couldn't remove that bookmark."))}>
              <Trash2 />
            </Button>
          </li>
        ))}
      </ul>
      {pages > 1 ? (
        <div className="flex items-center justify-between border-t border-border px-4 py-2 text-sm text-slate-600">
          <Button type="button" variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          Page {page} of {pages}
          <Button type="button" variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      ) : null}
    </Card>
  );
}
