"use client";

import { ArrowRight, ChevronDown, CircleCheck, Hourglass, PlayCircle, Search } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { EmptyState } from "@/components/shared";
import { Alert, Input } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { formatDateTime } from "@/lib/utils";
import { examAccess, listSessions } from "../api";
import { sessionPath, setupPath } from "../exams";
import type { CatalogueExam, ExamAccess, PracticeSession } from "../types";
import { SubjectIcon } from "./subject-icon";

/** The candidate's access to one examination; null while unknown or signed out. */
export function useExamAccess(examId: string | undefined): ExamAccess | null {
  const { status } = useSession();
  const [access, setAccess] = React.useState<ExamAccess | null>(null);
  React.useEffect(() => {
    if (status !== "authenticated" || !examId) return setAccess(null);
    let live = true;
    examAccess().then(
      (all) => live && setAccess(all.find((a) => a.examination_id === examId) ?? null),
      () => live && setAccess(null), // the practice pages check again and explain
    );
    return () => {
      live = false;
    };
  }, [status, examId]);
  return access;
}

/** The newest unfinished session in this examination, so a candidate can pick up where they stopped. */
function useUnfinished(examId: string | undefined, on: boolean): PracticeSession | null {
  const [session, setSession] = React.useState<PracticeSession | null>(null);
  React.useEffect(() => {
    if (!on || !examId) return setSession(null);
    let live = true;
    listSessions({ examination_id: examId, status: "ACTIVE", page_size: 1 }).then((p) => live && setSession(p.items[0] ?? null), () => undefined);
    return () => {
      live = false;
    };
  }, [on, examId]);
  return session;
}

export function SubjectPicker({ exam, label }: { exam: CatalogueExam | null; label: string }) {
  const [find, setFind] = React.useState("");
  const access = useExamAccess(exam?.examination_id);
  const unfinished = useUnfinished(exam?.examination_id, !!access?.has_access);
  if (!exam)
    return (
      <EmptyState
        icon={Hourglass}
        title="Practice is not available right now"
        description="We couldn't load the subjects. Please refresh the page in a moment."
      />
    );

  const subjects = [...exam.subjects].sort((a, b) => a.name.localeCompare(b.name));
  const open = subjects.filter((s) => s.has_questions);
  const later = subjects.filter((s) => !s.has_questions);
  const wanted = find.trim().toLowerCase();
  const shown = open.filter((s) => s.name.toLowerCase().includes(wanted));
  const resume = unfinished && exam.subjects.find((s) => s.subject_id === unfinished.subject_id);

  return (
    <section id="subjects" aria-labelledby="practice-heading" className="scroll-mt-20 lg:scroll-mt-36">
      <h2 id="practice-heading" className="text-xl font-bold text-navy-950 sm:text-2xl">{open.length ? "Choose a subject" : `${label} subjects`}</h2>
      {access?.has_access ? (
        <p className="mt-1.5 flex items-start gap-1.5 text-sm text-slate-700">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden />
          <span>
            Your subscription is active until {formatDateTime(access.access_until)}.{" "}
            <Link href="/account/practice" className="font-semibold text-emerald-800 underline underline-offset-4">See your progress</Link>
          </span>
        </p>
      ) : open.length ? (
        <p className="mt-1.5 text-[15px] text-slate-600">One subscription opens every subject in {label}.</p>
      ) : null}

      {unfinished && resume ? (
        <Link href={sessionPath(unfinished.id)} className="mt-5 flex items-center gap-4 rounded-xl bg-navy-900 p-4 text-white shadow-raised hover:bg-navy-800">
          <PlayCircle className="size-9 shrink-0 text-sun-300" aria-hidden />
          <span className="min-w-0">
            <span className="block text-sm text-navy-100">Carry on where you stopped</span>
            <span className="block truncate font-semibold">{resume.name} · {unfinished.mode === "MOCK" ? "Mock" : "Practice"}</span>
          </span>
          <ArrowRight className="ml-auto size-5 shrink-0" aria-hidden />
        </Link>
      ) : null}

      {!open.length ? (
        <Alert tone="info" className="mt-5" icon={<Hourglass aria-hidden />} title={`${label} questions are being prepared`}>
          No subject is open for practice yet, so subscriptions are not on sale for {label}. These are the subjects we will cover.
        </Alert>
      ) : null}

      {open.length > 8 ? (
        <div className="relative mt-5 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden />
          <Input type="search" aria-label="Find a subject" placeholder="Find a subject" value={find} onChange={(e) => setFind(e.target.value)} className="pl-9" />
        </div>
      ) : null}

      {shown.length ? (
        <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((s) => (
            <li key={s.subject_id}>
              <Link
                href={setupPath(exam.examination_id, s.subject_id)}
                className="group flex h-full items-center gap-4 rounded-xl border border-border bg-white p-4 shadow-card transition-colors hover:border-emerald-600 active:bg-navy-50"
              >
                <SubjectIcon name={s.name} />
                <span className="min-w-0 flex-1">
                  <span className="block font-semibold text-navy-950">{s.name}</span>
                  <span className="mt-0.5 block text-sm text-slate-600">
                    {s.ready ? `${s.session_size} questions · ${s.mock_minutes}-minute mock` : "Practice open · mock coming soon"}
                  </span>
                </span>
                <ArrowRight className="size-5 shrink-0 text-emerald-700 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      ) : open.length ? <p className="mt-5 text-sm text-slate-600">No open {label} subject matches “{find.trim()}”.</p> : null}

      {later.length ? (
        <details className="group mt-5 rounded-xl border border-border bg-slate-50" open={!open.length}>
          <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-[15px] font-medium text-navy-950 [&::-webkit-details-marker]:hidden">
            {open.length ? `${later.length} more subject${later.length === 1 ? "" : "s"} coming soon` : `${later.length} subjects coming soon`}
            <ChevronDown className="size-5 shrink-0 text-slate-500 transition-transform group-open:rotate-180" aria-hidden />
          </summary>
          <ul className="flex flex-wrap gap-2 px-4 pb-4">
            {later.map((s) => <li key={s.subject_id} className="rounded-full border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700">{s.name}</li>)}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
