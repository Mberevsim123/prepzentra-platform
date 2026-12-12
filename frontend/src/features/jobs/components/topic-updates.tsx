import { ArrowRight, Newspaper } from "lucide-react";
import Link from "next/link";
import { EmptyState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { listJobs } from "@/features/jobs/api";
import { JobCard } from "@/features/jobs/components/job-card";

/** Latest blog posts in one topic, for the topic landing pages (Scholarships, Civil Service). */
export async function TopicUpdates({ topic, title, limit = 6, emptyText }: { topic: string; title: string; limit?: number; emptyText: string }) {
  const result = await listJobs({ category: topic, page: 1, page_size: limit }).catch(() => null);
  const items = result?.items ?? [];
  return (
    <section aria-labelledby={`${topic}-updates`}>
      <div className="mb-4 flex items-end justify-between gap-4">
        <h2 id={`${topic}-updates`} className="text-xl font-semibold text-navy-950">{title}</h2>
        <Link href={`/blog?category=${topic}`} className="inline-flex items-center gap-1 text-sm font-semibold text-emerald-800 hover:underline">
          All updates <ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>
      {items.length ? (
        <ul className="grid auto-rows-fr gap-5 md:grid-cols-2 xl:grid-cols-3">
          {items.map((job) => (
            <li key={job.id} className="flex"><JobCard job={job} /></li>
          ))}
        </ul>
      ) : (
        <EmptyState icon={Newspaper} title="No updates yet" description={emptyText}
          action={<Button asChild variant="outline"><Link href="/blog">Browse the blog</Link></Button>} />
      )}
    </section>
  );
}
