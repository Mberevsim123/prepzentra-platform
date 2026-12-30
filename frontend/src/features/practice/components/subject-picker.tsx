"use client";

import { ArrowRight, CircleCheck, Hourglass, Search } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { EmptyState, SectionHeading } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { formatDateTime } from "@/lib/utils";
import { examAccess } from "../api";
import { PLANS_PATH, setupPath } from "../exams";
import type { CatalogueExam, ExamAccess } from "../types";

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

export function SubjectPicker({ exam, label }: { exam: CatalogueExam | null; label: string }) {
  const [find, setFind] = React.useState("");
  const access = useExamAccess(exam?.examination_id);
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
  const wanted = find.trim().toLowerCase();
  const shown = [...open, ...subjects.filter((s) => !s.has_questions)].filter((s) => s.name.toLowerCase().includes(wanted));

  return (
    <section aria-labelledby="practice-heading">
      <SectionHeading
        id="practice-heading"
        title={`Practise ${label} online`}
        description="Choose a subject to begin. One subscription covers every subject in the examination."
        action={
          open.length && !access?.has_access ? (
            <Button asChild>
              <Link href={`${PLANS_PATH}?exam=${exam.body}`}>
                See plans <ArrowRight />
              </Link>
            </Button>
          ) : null
        }
      />
      {access?.has_access ? (
        <Alert tone="success" className="mt-5" icon={<CircleCheck aria-hidden />}>
          Your {label} subscription is active until {formatDateTime(access.access_until)}.{" "}
          <Link href="/account/practice" className="font-semibold underline underline-offset-4">
            See your progress
          </Link>
        </Alert>
      ) : null}
      {!open.length ? (
        <Alert tone="info" className="mt-5" icon={<Hourglass aria-hidden />} title={`${label} questions are being prepared`}>
          No subject is open for practice yet, so subscriptions are not on sale for {label}. These are the subjects we will cover.
        </Alert>
      ) : null}

      {exam.subjects.length > 12 ? (
        <div className="relative mt-5 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden />
          <Input type="search" aria-label="Find a subject" placeholder="Find a subject" value={find} onChange={(e) => setFind(e.target.value)} className="pl-9" />
        </div>
      ) : null}

      <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((s) => (
          <li key={s.subject_id}>
            {s.has_questions ? (
              <Link
                href={setupPath(exam.examination_id, s.subject_id)}
                className="group flex h-full items-center justify-between gap-3 rounded-lg border border-border bg-white p-4 shadow-card transition-colors hover:border-sun-400"
              >
                <span>
                  <span className="block font-semibold text-navy-950">{s.name}</span>
                  <span className="mt-0.5 block text-sm text-slate-600">
                    {s.ready ? `${s.session_size} questions · ${s.mock_minutes}-minute mock` : "Practice open · mock coming soon"}
                  </span>
                </span>
                <ArrowRight className="size-5 shrink-0 text-emerald-700 transition-transform group-hover:translate-x-0.5" aria-hidden />
              </Link>
            ) : (
              <div className="flex h-full items-center justify-between gap-3 rounded-lg border border-dashed border-slate-300 p-4">
                <span className="font-medium text-slate-700">{s.name}</span>
                <span className="shrink-0 text-sm text-slate-600">Coming soon</span>
              </div>
            )}
          </li>
        ))}
      </ul>
      {!shown.length ? <p className="mt-5 text-sm text-slate-600">No {label} subject matches “{find.trim()}”.</p> : null}
    </section>
  );
}
