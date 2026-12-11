import { Building2, Clock, MapPin } from "lucide-react";
import Link from "next/link";
import { Badge, Card } from "@/components/ui/primitives";
import type { Job } from "@/lib/api/types";
import { cn, deadlineLabel, formatDate } from "@/lib/utils";

export function DeadlineBadge({ job }: { job: Job }) {
  const d = deadlineLabel(job.is_expired ? new Date(0).toISOString() : job.application_deadline);
  return <Badge tone={d.tone === "closed" ? "neutral" : d.tone === "soon" ? "warning" : "success"}>{d.label}</Badge>;
}

export function JobCard({ job, compact = false }: { job: Job; compact?: boolean }) {
  return (
    <Card className={cn("relative flex h-full w-full flex-col p-5 transition-shadow hover:shadow-raised", job.is_expired && "opacity-80")}>
      <div className="flex flex-wrap items-center gap-2">
        <DeadlineBadge job={job} />
        {job.category ? <Badge tone="navy">{job.category.name}</Badge> : null}
      </div>
      <h3 className="mt-3 line-clamp-2 min-h-[2lh] text-base font-semibold leading-snug text-navy-950">
        <Link href={`/jobs/${job.slug}`} className="after:absolute after:inset-0 after:rounded-lg hover:underline underline-offset-4">
          {job.title}
        </Link>
      </h3>
      <ul className="mt-2 space-y-1 text-sm text-slate-600">
        <li className="flex items-center gap-2">
          <Building2 className="size-4 shrink-0 text-slate-400" aria-hidden />
          {job.employer?.name ?? "Public employer"}
        </li>
        {job.location ? (
          <li className="flex items-center gap-2">
            <MapPin className="size-4 shrink-0 text-slate-400" aria-hidden />
            {job.location}
          </li>
        ) : null}
      </ul>
      {!compact && job.summary ? <p className="mt-3 line-clamp-2 text-sm leading-relaxed text-slate-700">{job.summary}</p> : null}
      <p className="mt-auto flex items-center gap-1.5 pt-4 text-xs text-slate-500">
        <Clock className="size-3.5" aria-hidden /> Posted {formatDate(job.published_at)}
      </p>
    </Card>
  );
}
