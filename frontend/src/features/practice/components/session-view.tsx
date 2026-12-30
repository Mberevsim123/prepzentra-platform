"use client";

import { ArrowLeft, ArrowRight, Bookmark, BookmarkCheck, CircleCheck, CircleX, Flag, Lock, Trophy } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { ErrorState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/overlays";
import { Alert, Badge, Card, Field, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { RequireAuth } from "@/features/auth/require-auth";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import { finishSession, getCatalogue, getQuestion, getSession, reportQuestion, sendAnswer, setBookmark } from "../api";
import { examPath, PLANS_PATH, setupPath } from "../exams";
import type { ItemState, Letter, PracticeQuestion, PracticeSessionDetail, ReportReason } from "../types";
import { Countdown } from "./countdown";

export function SessionView({ sessionId }: { sessionId: string }) {
  return (
    <RequireAuth>
      <Practice sessionId={sessionId} />
    </RequireAuth>
  );
}

const asError = (e: unknown) => (e instanceof ApiError ? e : new ApiError(0, "UNKNOWN", "Something went wrong. Please try again."));

function Practice({ sessionId }: { sessionId: string }) {
  const [session, setSession] = React.useState<PracticeSessionDetail | null>(null);
  const [names, setNames] = React.useState<{ body: string; subject: string } | null>(null);
  const [failed, setFailed] = React.useState<ApiError | null>(null);
  const [position, setPosition] = React.useState<number | null>(null); // null: the result page
  const [confirming, setConfirming] = React.useState(false);
  const [finishing, setFinishing] = React.useState(false);
  /** Mock answers save in the background, one after another; finishing waits for the last one. */
  const saving = React.useRef<Promise<unknown>>(Promise.resolve());

  const refresh = React.useCallback(async () => {
    const s = await getSession(sessionId);
    setSession(s);
    return s;
  }, [sessionId]);

  const open = React.useCallback(async () => {
    setFailed(null);
    try {
      const s = await refresh();
      if (s.status === "ACTIVE") setPosition(s.items.find((i) => i.state === "UNANSWERED")?.position ?? 1);
      const exam = (await getCatalogue().catch(() => [])).find((e) => e.examination_id === s.examination_id);
      const subject = exam?.subjects.find((x) => x.subject_id === s.subject_id);
      if (exam && subject) setNames({ body: exam.body, subject: subject.name });
    } catch (e) {
      setFailed(asError(e));
    }
  }, [refresh]);
  React.useEffect(() => void open(), [open]);

  const setState = React.useCallback((at: number, state: ItemState) => {
    setSession((s) => (s ? { ...s, items: s.items.map((i) => (i.position === at ? { ...i, state } : i)) } : s));
  }, []);

  /** The server closes a mock at its deadline the next time it is read; ask until it says so. */
  const timeUp = React.useCallback(async () => {
    setConfirming(false);
    await saving.current;
    for (let i = 0; i < 5; i++) {
      const s = await refresh().catch(() => null);
      if (s?.status === "COMPLETED") {
        setPosition(null);
        toast.info("Time is up. Your answers have been marked.");
        return;
      }
      await new Promise((r) => setTimeout(r, 1500));
    }
    toast.error("Time is up, but we couldn't load your result. Please refresh the page.");
  }, [refresh]);

  async function finish() {
    setFinishing(true);
    try {
      await saving.current;
      setSession(await finishSession(sessionId));
      setConfirming(false);
      setPosition(null);
      window.scrollTo({ top: 0 });
    } catch (e) {
      toast.error(asError(e).message);
    } finally {
      setFinishing(false);
    }
  }

  if (failed)
    return (
      <ErrorState
        title={failed.status === 404 || failed.status === 422 ? "We couldn't find this session" : "We couldn't open this session"}
        description={failed.status === 404 || failed.status === 422 ? "It may belong to another account." : failed.message}
        action={failed.status === 404 || failed.status === 422
          ? <Button asChild variant="outline"><Link href="/account/practice">My practice</Link></Button>
          : <Button variant="outline" onClick={() => void open()}>Try again</Button>}
      />
    );
  if (!session) return <div aria-busy="true" aria-label="Loading" className="space-y-4"><Skeleton className="h-10 w-72" /><Skeleton className="h-96 w-full" /></div>;

  const active = session.status === "ACTIVE";
  const mock = session.mode === "MOCK";
  const unanswered = session.items.filter((i) => i.state === "UNANSWERED").length;
  const title = names ? `${names.body} ${names.subject}` : "Practice";

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div>
          <p className="text-sm font-semibold text-emerald-800">{mock ? "Mock examination" : "Practice"}</p>
          <h1 className="text-xl font-bold text-navy-950 sm:text-2xl">{title}</h1>
        </div>
        <div className="flex items-center gap-2">
          {active && session.deadline_at ? <Countdown deadline={session.deadline_at} serverTime={session.server_time} onEnd={() => void timeUp()} /> : null}
          {active ? <Button variant="outline" size="sm" onClick={() => setConfirming(true)}>Finish</Button>
            : position !== null ? <Button variant="outline" size="sm" onClick={() => setPosition(null)}>See result</Button> : null}
        </div>
      </div>

      {position === null ? (
        <Result session={session} body={names?.body} onReview={setPosition} />
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_17rem] lg:items-start">
          <Question
            key={position}
            session={session}
            position={position}
            body={names?.body}
            saving={saving}
            onGo={(p) => { setPosition(p); window.scrollTo({ top: 0 }); }}
            onState={setState}
            onCompleted={() => void refresh().catch(() => undefined)}
            onFinish={() => (active ? setConfirming(true) : setPosition(null))}
            onClosed={() => void refresh().then((s) => s.status === "COMPLETED" && setPosition(null), () => undefined)}
          />
          <Grid session={session} position={position} onGo={setPosition} />
        </div>
      )}

      <Modal open={confirming} onOpenChange={setConfirming} title={mock ? "Finish this mock?" : "Finish this session?"}>
        <p className="text-sm text-slate-700">
          {unanswered
            ? `You have not answered ${unanswered} question${unanswered === 1 ? "" : "s"}. ${unanswered === 1 ? "It" : "They"} will be marked as missed.`
            : "You have answered every question."}{" "}
          You can't change your answers afterwards.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirming(false)}>Keep going</Button>
          <Button loading={finishing} onClick={finish}>Finish and see my result</Button>
        </div>
      </Modal>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ one question
function Question({ session, position, body, saving, onGo, onState, onCompleted, onFinish, onClosed }: {
  session: PracticeSessionDetail;
  position: number;
  body?: string;
  saving: React.RefObject<Promise<unknown>>;
  onGo: (position: number) => void;
  onState: (position: number, state: ItemState) => void;
  onCompleted: () => void;
  onFinish: () => void;
  onClosed: () => void;
}) {
  const [q, setQ] = React.useState<PracticeQuestion | null>(null);
  const [error, setError] = React.useState<ApiError | null>(null);
  const [picked, setPicked] = React.useState<Letter | null>(null);
  const [status, setStatus] = React.useState<"idle" | "saving" | "saved" | "failed">("idle");
  const [reporting, setReporting] = React.useState(false);
  const heading = React.useRef<HTMLHeadingElement>(null);
  const latest = React.useRef(0);
  const mock = session.mode === "MOCK";
  const active = session.status === "ACTIVE";
  const last = position >= session.total;

  const load = React.useCallback(async () => {
    setError(null);
    try {
      const found = await getQuestion(session.id, position);
      setQ(found);
      setPicked(found.chosen_option);
    } catch (e) {
      const err = asError(e);
      if (err.code === "QUESTION_REMOVED") onState(position, "REMOVED");
      setError(err);
    }
  }, [session.id, position, onState]);
  React.useEffect(() => void load(), [load]);

  // Move keyboard and screen-reader users to the new question.
  const loaded = !!q;
  React.useEffect(() => {
    if (loaded) heading.current?.focus({ preventScroll: true });
  }, [loaded]);

  function send(option: Letter) {
    const turn = ++latest.current;
    setStatus("saving");
    const run = saving.current.then(async () => {
      try {
        const a = await sendAnswer(session.id, position, option);
        if (turn !== latest.current) return;
        setQ((cur) => (cur ? { ...cur, chosen_option: a.chosen_option, result: a.result } : cur));
        setStatus("saved");
        onState(position, a.result ? (a.result.correct ? "CORRECT" : "INCORRECT") : "ANSWERED");
        if (a.session_completed) onCompleted();
      } catch (e) {
        if (turn !== latest.current) return;
        const err = asError(e);
        setStatus("failed");
        if (err.code === "SESSION_FINISHED") return onClosed();
        if (err.code === "ALREADY_ANSWERED") return void load(); // answered in another tab
        if (err.code === "QUESTION_REMOVED" || err.code === "SUBSCRIPTION_REQUIRED") return setError(err);
        toast.error(err.status === 429 ? "You are answering very quickly. Wait a few seconds and try again." : `Question ${position} was not saved. ${err.message}`);
      }
    });
    saving.current = run;
  }

  function choose(option: Letter) {
    setPicked(option);
    if (mock) send(option);
  }

  async function toggleBookmark() {
    if (!q) return;
    const on = !q.bookmarked;
    setQ({ ...q, bookmarked: on });
    try {
      await setBookmark(q.question_id, on);
    } catch (e) {
      setQ((cur) => (cur ? { ...cur, bookmarked: !on } : cur));
      toast.error(asError(e).message);
    }
  }

  const steps = (
    <div className="mt-6 flex items-center justify-between gap-3">
      <Button variant="outline" disabled={position <= 1} onClick={() => onGo(position - 1)}><ArrowLeft /> Previous</Button>
      {last ? <Button variant={active ? "primary" : "outline"} onClick={onFinish}>{active ? "Finish" : "See result"}</Button>
        : <Button variant={!mock && active && !q?.result && !error ? "outline" : "primary"} onClick={() => onGo(position + 1)}>Next <ArrowRight /></Button>}
    </div>
  );

  if (error) {
    const removed = error.code === "QUESTION_REMOVED";
    const locked = error.code === "SUBSCRIPTION_REQUIRED";
    return (
      <Card className="p-5 sm:p-7">
        <Alert tone={removed ? "info" : "warning"} role="alert" icon={locked ? <Lock aria-hidden /> : undefined} title={removed ? "This question was withdrawn" : locked ? "Your subscription has ended" : "We couldn't load this question"}>
          {removed ? "It won't count towards your score. Please go to the next one."
            : locked ? "Your answers and scores are safe. Subscribe again to open the questions."
            : error.status === 429 ? "You are moving very quickly. Wait a few seconds and try again." : error.message}
          {locked ? <Link href={`${PLANS_PATH}${body ? `?exam=${body}` : ""}`} className="mt-2 block font-semibold underline underline-offset-4">See plans</Link>
            : !removed ? <button type="button" onClick={() => void load()} className="mt-2 block font-semibold underline underline-offset-4">Try again</button> : null}
        </Alert>
        {steps}
      </Card>
    );
  }
  if (!q) return <Skeleton className="h-96 w-full" />;

  const result = q.result;
  const locked = !active || !!result;
  return (
    <Card className="min-w-0 p-5 sm:p-7">
      <div className="flex flex-wrap items-center gap-2">
        <h2 ref={heading} tabIndex={-1} className="mr-1 text-base font-semibold text-navy-950 outline-none">Question {position} of {q.total}</h2>
        <Badge>{q.topic}</Badge>
        <Badge tone="navy">{q.kind === "PAST" ? `Past question${q.paper_year ? ` · ${q.paper_year}` : ""}` : q.written_with_ai ? "Practice question · written with AI" : "Practice question"}</Badge>
      </div>

      {q.passage ? <div className="mt-5 max-h-96 overflow-y-auto whitespace-pre-line rounded-lg border border-border bg-slate-50 p-4 text-[15px] leading-relaxed text-navy-950" tabIndex={0} role="region" aria-label="Passage">{q.passage}</div> : null}

      <fieldset className="mt-5">
        <legend className="whitespace-pre-line break-words text-lg leading-relaxed text-navy-950">{q.stem}</legend>
        <div className="mt-5 space-y-3">
          {q.options.map((o) => {
            const chosen = (result ? q.chosen_option : picked) === o.label;
            const right = result?.correct_option === o.label;
            const wrong = !!result && chosen && !right;
            return (
              <label
                key={o.label}
                className={cn(
                  "flex items-start gap-3 rounded-lg border p-4 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
                  right ? "border-emerald-700 bg-emerald-50" : wrong ? "border-red-700 bg-red-50" : chosen ? "border-slate-800 bg-slate-100" : "border-border bg-white",
                  locked ? "cursor-default" : "cursor-pointer hover:border-slate-400",
                )}
              >
                <input type="radio" name={`option-${position}`} value={o.label} checked={chosen} disabled={locked || (!mock && status === "saving")} onChange={() => choose(o.label)} className="sr-only" />
                <span className={cn("flex size-7 shrink-0 items-center justify-center rounded-full border text-sm font-semibold", chosen ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 bg-white text-navy-950")}>{o.label}</span>
                <span className="min-w-0 flex-1 whitespace-pre-line break-words pt-0.5 text-[15px] leading-relaxed text-navy-950">{o.text}</span>
                {right ? <span className="flex shrink-0 items-center gap-1 pt-1 text-sm font-semibold text-emerald-800"><CircleCheck className="size-4" aria-hidden /> Correct answer</span>
                  : wrong ? <span className="flex shrink-0 items-center gap-1 pt-1 text-sm font-semibold text-red-800"><CircleX className="size-4" aria-hidden /> Your answer</span> : null}
              </label>
            );
          })}
        </div>
      </fieldset>

      {!locked && !mock ? <Button size="lg" className="mt-5 w-full sm:w-auto" disabled={!picked} loading={status === "saving"} onClick={() => picked && send(picked)}>Check my answer</Button> : null}

      <div role="status" aria-live="polite">
        {mock && active && status !== "idle" ? (
          <p className={cn("mt-4 text-sm", status === "failed" ? "font-medium text-red-700" : "text-slate-600")}>
            {status === "saving" ? "Saving…" : status === "saved" ? "Answer saved. You can change it until you finish." : "Your answer was not saved. Please choose it again."}
          </p>
        ) : null}
        {result ? (
          <Alert tone={result.correct ? "success" : result.correct === null ? "info" : "danger"} className="mt-5" title={result.correct ? "Correct" : result.correct === null ? `You did not answer. The answer is ${result.correct_option}` : `Not quite. The answer is ${result.correct_option}`}>
            <p className="whitespace-pre-line break-words">{result.explanation}</p>
          </Alert>
        ) : null}
      </div>

      {q.attribution ? <p className="mt-4 text-xs text-slate-600">Source: {q.attribution}</p> : null}
      {steps}
      <div className="mt-5 flex flex-wrap gap-2 border-t border-border pt-4">
        <Button variant="ghost" size="sm" aria-pressed={q.bookmarked} onClick={() => void toggleBookmark()}>
          {q.bookmarked ? <BookmarkCheck className="text-emerald-700" /> : <Bookmark />} {q.bookmarked ? "Bookmarked" : "Bookmark"}
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setReporting(true)}><Flag /> Report a problem</Button>
      </div>
      <ReportDialog questionId={q.question_id} open={reporting} onOpenChange={setReporting} />
    </Card>
  );
}

const REASONS: { value: ReportReason; label: string }[] = [
  { value: "WRONG_ANSWER", label: "The answer is wrong" },
  { value: "WRONG_EXPLANATION", label: "The explanation is wrong" },
  { value: "UNCLEAR", label: "The question is unclear" },
  { value: "OFF_SYLLABUS", label: "It is not in the syllabus" },
  { value: "OTHER", label: "Something else" },
];

function ReportDialog({ questionId, open, onOpenChange }: { questionId: string; open: boolean; onOpenChange: (o: boolean) => void }) {
  const [reason, setReason] = React.useState<ReportReason>("WRONG_ANSWER");
  const [details, setDetails] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (reason === "OTHER" && !details.trim()) return setError("Please say what is wrong.");
    setBusy(true);
    setError(null);
    try {
      await reportQuestion(questionId, reason, details.trim());
      toast.success("Thank you. Our team will check this question.");
      onOpenChange(false);
    } catch (err) {
      setError(asError(err).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="Report a problem with this question">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <Field id="report-reason" label="What is wrong?">
          <Select id="report-reason" value={reason} onChange={(e) => setReason(e.target.value as ReportReason)}>
            {REASONS.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </Select>
        </Field>
        <Field id="report-details" label={reason === "OTHER" ? "Details" : "Details (optional)"} error={error}>
          <Textarea id="report-details" rows={4} maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" loading={busy}>Send report</Button>
        </div>
      </form>
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------------ question list and result
// Green and red mean marked. An answer that is only saved stays grey, so a mock never looks as if it gives results away.
const STATE: Record<ItemState, { look: string; words: string }> = {
  UNANSWERED: { look: "border-slate-300 bg-white text-navy-950", words: "not answered" },
  ANSWERED: { look: "border-slate-800 bg-slate-800 text-white", words: "answered" },
  CORRECT: { look: "border-emerald-700 bg-emerald-700 text-white", words: "correct" },
  INCORRECT: { look: "border-red-700 bg-red-50 text-red-800", words: "wrong" },
  REMOVED: { look: "border-dashed border-slate-300 bg-slate-50 text-slate-500 line-through", words: "withdrawn" },
};

function Grid({ session, position, onGo, className }: { session: PracticeSessionDetail; position?: number; onGo: (p: number) => void; className?: string }) {
  const done = session.items.filter((i) => i.state !== "UNANSWERED").length;
  return (
    <Card className={cn("p-4 lg:sticky lg:top-32", className)}>
      <nav aria-label="Questions">
        <p className="mb-3 text-sm font-medium text-navy-950">{session.status === "ACTIVE" ? `${done} of ${session.total} done` : "Review any question"}</p>
        <ol className="grid grid-cols-8 gap-1.5 sm:grid-cols-12 lg:grid-cols-6">
          {session.items.map((i) => (
            <li key={i.position}>
              <button
                type="button"
                onClick={() => onGo(i.position)}
                aria-label={`Question ${i.position}, ${STATE[i.state].words}`}
                aria-current={i.position === position ? "step" : undefined}
                className={cn("flex h-9 w-full items-center justify-center rounded-md border text-sm font-medium tabular-nums hover:opacity-80", STATE[i.state].look, i.position === position && "ring-2 ring-sun-500 ring-offset-1")}
              >
                {i.position}
              </button>
            </li>
          ))}
        </ol>
      </nav>
    </Card>
  );
}

function Result({ session, body, onReview }: { session: PracticeSessionDetail; body?: string; onReview: (p: number) => void }) {
  const score = session.score ?? 0;
  const outOf = session.marked_out_of ?? 0;
  const missed = outOf - (session.answered ?? 0);
  const wrong = session.items.find((i) => i.state === "INCORRECT");
  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_22rem] lg:items-start">
      <Card className="p-6 text-center sm:p-10">
        <Trophy className="mx-auto size-10 text-sun-600" aria-hidden />
        <h2 className="mt-3 text-lg font-semibold text-navy-950">Your result</h2>
        <p className="mt-2 text-5xl font-bold tabular-nums text-navy-950">{outOf ? Math.round((score / outOf) * 100) : 0}%</p>
        <p className="mt-2 text-slate-600">
          {score} of {outOf} right{missed > 0 ? `, ${missed} not answered` : ""}
        </p>
        <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
          <Button onClick={() => onReview(wrong?.position ?? 1)}>{wrong ? "Go over my mistakes" : "Review the questions"}</Button>
          <Button asChild variant="outline"><Link href={setupPath(session.examination_id, session.subject_id)}>Practise again</Link></Button>
        </div>
        {body ? <Link href={examPath(body)} className="mt-5 inline-block text-sm font-medium text-emerald-800 underline-offset-4 hover:underline">Choose another {body} subject</Link> : null}
      </Card>
      <Grid session={session} onGo={onReview} className="lg:static" />
    </div>
  );
}
