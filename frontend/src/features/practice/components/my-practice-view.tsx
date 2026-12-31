"use client";

import { ArrowRight, GraduationCap, PlayCircle } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { EmptyState, ErrorState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Badge, Card, Skeleton } from "@/components/ui/primitives";
import { useAsync } from "@/features/account/use-async";
import { formatDate, formatDateTime } from "@/lib/utils";
import { getCatalogue, listSessions, mySubscriptions, subjectProgress } from "../api";
import { PLANS_PATH, sessionPath, setupPath } from "../exams";
import type { CatalogueExam, ExamSubscription, PracticeSession } from "../types";
import { ProgressBars } from "./progress-bars";

const STATE: Record<ExamSubscription["state"], { label: string; tone: "success" | "navy" | "neutral" | "danger" }> = {
  ACTIVE: { label: "Active", tone: "success" },
  UPCOMING: { label: "Starts later", tone: "navy" },
  EXPIRED: { label: "Ended", tone: "neutral" },
  REVOKED: { label: "Cancelled", tone: "danger" },
};

export function MyPracticeView() {
  const load = useAsync(() => Promise.all([getCatalogue(), mySubscriptions(), listSessions({ status: "ACTIVE", page_size: 50 })]));
  if (load.loading) return <div className="space-y-4" aria-busy="true" aria-label="Loading"><Skeleton className="h-8 w-56" /><Skeleton className="h-40 w-full" /><Skeleton className="h-40 w-full" /></div>;
  if (load.error || !load.data)
    return <ErrorState title="We couldn't load your practice" description="Check your connection and try again. Your scores are safe." action={<Button variant="outline" onClick={load.retry}>Try again</Button>} />;
  const [catalogue, subscriptions, open] = load.data;
  const name = (s: PracticeSession) => {
    const exam = catalogue.find((e) => e.examination_id === s.examination_id);
    return `${exam?.body ?? ""} ${exam?.subjects.find((x) => x.subject_id === s.subject_id)?.name ?? "Practice"}`.trim();
  };
  const current = subscriptions.filter((s) => s.state === "ACTIVE" || s.state === "UPCOMING");
  const past = subscriptions.filter((s) => !current.includes(s));

  return (
    <div className="space-y-10">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold text-navy-950">My practice</h1>
          <p className="mt-1 text-sm text-slate-600">Your examination subscription, unfinished sessions and scores.</p>
        </div>
        {subscriptions.length ? <Button asChild variant="outline"><Link href={PLANS_PATH}>{current.length ? "Renew or change plan" : "Subscribe again"}</Link></Button> : null}
      </div>

      <section aria-labelledby="subscription-heading">
        <h2 id="subscription-heading" className="mb-3 text-lg font-semibold text-navy-950">Subscription</h2>
        {subscriptions.length ? (
          <ul className="space-y-3">
            {[...current, ...past.slice(0, 5)].map((s) => (
              <li key={s.id}>
                <Card className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div>
                    <p className="font-medium text-navy-950">{s.plan_name}</p>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {s.state === "REVOKED" ? `Ended ${formatDateTime(s.revoked_at)}` : `${formatDateTime(s.starts_at)} to ${formatDateTime(s.ends_at)}`} ·{" "}
                      <Link href={`/account/orders/${s.order_id}`} className="underline underline-offset-4">Order {s.order_reference}</Link>
                    </p>
                  </div>
                  <Badge tone={STATE[s.state].tone}>{STATE[s.state].label}</Badge>
                </Card>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={GraduationCap} title="No subscription yet" description="Subscribe to practise JAMB, WAEC or NECO questions with marking and explanations." action={<Button asChild><Link href={PLANS_PATH}>See plans</Link></Button>} />
        )}
      </section>

      {open.items.length ? (
        <section aria-labelledby="open-heading">
          <h2 id="open-heading" className="mb-3 text-lg font-semibold text-navy-950">Carry on</h2>
          <ul className="grid gap-3 sm:grid-cols-2">
            {open.items.map((s) => (
              <li key={s.id}>
                <Link href={sessionPath(s.id)} className="flex items-center justify-between gap-3 rounded-lg border border-border bg-white p-4 shadow-card hover:border-sun-400">
                  <span>
                    <span className="block font-semibold text-navy-950">{name(s)}</span>
                    <span className="block text-sm text-slate-600">{s.mode === "MOCK" ? `Mock · ends ${formatDateTime(s.deadline_at)}` : `Practice · ${s.total} questions`}</span>
                  </span>
                  <PlayCircle className="size-6 shrink-0 text-emerald-700" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <Progress catalogue={catalogue} />
      <History name={name} />
    </div>
  );
}

function Progress({ catalogue }: { catalogue: CatalogueExam[] }) {
  const load = useAsync(async () => {
    const rows = await Promise.all(catalogue.map(async (exam) => ({ exam, rows: await subjectProgress(exam.examination_id) })));
    return rows.filter((r) => r.rows.length);
  }, [catalogue]);
  return (
    <section aria-labelledby="scores-heading">
      <h2 id="scores-heading" className="mb-3 text-lg font-semibold text-navy-950">Scores by subject</h2>
      {load.loading ? <Skeleton className="h-32 w-full" /> : load.error ? (
        <p className="text-sm text-slate-600">We couldn't load your scores. <button type="button" className="font-semibold underline underline-offset-4" onClick={load.retry}>Try again</button></p>
      ) : load.data?.length ? (
        <div className="grid gap-4 md:grid-cols-2">
          {load.data.map(({ exam, rows }) => (
            <Card key={exam.examination_id} className="p-5">
              <h3 className="font-semibold text-navy-950">{exam.body}</h3>
              <ProgressBars className="mt-4" rows={rows} label={(r) => <Link href={setupPath(exam.examination_id, r.id)} className="underline-offset-4 hover:underline">{r.name}</Link>} />
            </Card>
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-600">Your scores appear here after your first answers.</p>
      )}
    </section>
  );
}

function History({ name }: { name: (s: PracticeSession) => string }) {
  const [page, setPage] = React.useState(1);
  const list = useAsync(() => listSessions({ status: "COMPLETED", page, page_size: 10 }), [page]);
  if (!list.data?.total) return null;
  const pages = Math.ceil(list.data.total / list.data.page_size);
  return (
    <section aria-labelledby="history-heading">
      <h2 id="history-heading" className="mb-3 text-lg font-semibold text-navy-950">Finished sessions</h2>
      <Card>
        <ul className="divide-y divide-border">
          {list.data.items.map((s) => (
            <li key={s.id}>
              <Link href={sessionPath(s.id)} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50">
                <span className="min-w-0">
                  <span className="block font-medium text-navy-950">{name(s)}</span>
                  <span className="block text-sm text-slate-600">{s.mode === "MOCK" ? "Mock" : "Practice"} · {formatDate(s.finished_at)}</span>
                </span>
                <span className="flex shrink-0 items-center gap-3 text-sm font-semibold tabular-nums text-navy-950">{s.score} / {s.marked_out_of} <ArrowRight className="size-4 text-slate-500" aria-hidden /></span>
              </Link>
            </li>
          ))}
        </ul>
        {pages > 1 ? (
          <div className="flex items-center justify-between border-t border-border px-4 py-2 text-sm text-slate-600">
            <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            Page {page} of {pages}
            <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        ) : null}
      </Card>
    </section>
  );
}
