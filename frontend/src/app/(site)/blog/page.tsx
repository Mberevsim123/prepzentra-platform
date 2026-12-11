import { Newspaper, ShieldAlert } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { EmptyState, PageHeader } from "@/components/shared";
import { Pagination } from "@/components/shared/pagination";
import { Button } from "@/components/ui/button";
import { Alert, Container, Input, Label, Select } from "@/components/ui/primitives";
import { listJobCategories, listJobs } from "@/features/jobs/api";
import { JobCard } from "@/features/jobs/components/job-card";
import { NIGERIAN_STATES } from "@/lib/nigeria";

export const metadata: Metadata = {
  title: "Blog: job updates, civil service and admissions",
  description:
    "Recruitment updates, civil service openings, graduate trainee programmes, health and nursing roles, and admissions news in Nigeria — summarised from official sources, with deadlines and application links.",
  alternates: { canonical: "/blog" },
};

/** Topics shown as tabs, in this order; any other category an editor creates is listed after them. */
const TOPIC_ORDER = ["job-updates", "civil-service", "graduate-trainee", "health-nursing", "admissions-scholarships"];

type SP = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || undefined;

export default async function BlogPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const query = {
    q: one(sp.q)?.slice(0, 120),
    category: one(sp.category),
    state: one(sp.state),
    include_expired: one(sp.include_expired) === "true",
    page: Math.max(1, Number(one(sp.page)) || 1),
    page_size: 9,
  };
  const [result, rawCategories] = await Promise.all([listJobs(query), listJobCategories()]);
  const rank = (slug: string) => (TOPIC_ORDER.includes(slug) ? TOPIC_ORDER.indexOf(slug) : TOPIC_ORDER.length);
  const categories = [...rawCategories].sort((a, b) => rank(a.slug) - rank(b.slug) || a.name.localeCompare(b.name));
  const active = categories.find((c) => c.slug === query.category);
  const topicHref = (slug?: string) => (slug ? `/blog?category=${encodeURIComponent(slug)}` : "/blog");

  return (
    <>
      <PageHeader
        breadcrumbs={active ? [{ label: "Home", href: "/" }, { label: "Blog", href: "/blog" }, { label: active.name }] : [{ label: "Home", href: "/" }, { label: "Blog" }]}
        title={active ? active.name : "PrepZentra Blog"}
        description="Job updates, civil service openings, graduate programmes and admissions news, summarised from official sources with eligibility, deadlines and application links. Reading and applying is always free."
      />
      <Container className="py-8 lg:py-10">
        <nav aria-label="Blog topics" className="-mx-4 mb-6 overflow-x-auto px-4 sm:mx-0 sm:px-0">
          <ul className="flex w-max gap-2 sm:w-auto sm:flex-wrap">
            {[{ slug: undefined, name: "All posts" }, ...categories].map((t) => {
              const on = (t.slug ?? undefined) === query.category;
              return (
                <li key={t.slug ?? "all"}>
                  <Link
                    href={topicHref(t.slug)}
                    aria-current={on ? "page" : undefined}
                    className={
                      on
                        ? "inline-flex h-9 items-center rounded-full bg-navy-950 px-4 text-sm font-semibold text-white"
                        : "inline-flex h-9 items-center rounded-full border border-border bg-white px-4 text-sm font-medium text-slate-700 hover:border-slate-300 hover:text-navy-950"
                    }
                  >
                    {t.name}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        {/* Plain GET form: works without JavaScript and produces shareable URLs. */}
        <form action="/blog" className="grid gap-3 rounded-lg border border-border bg-white p-4 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1fr_auto] lg:items-end">
          <div>
            <Label htmlFor="jobs-q">Keyword</Label>
            <Input id="jobs-q" name="q" type="search" defaultValue={query.q} placeholder="Role, employer or location" />
          </div>
          <div>
            <Label htmlFor="jobs-category">Topic</Label>
            <Select id="jobs-category" name="category" defaultValue={query.category ?? ""}>
              <option value="">All topics</option>
              {categories.map((c) => (
                <option key={c.id} value={c.slug}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label htmlFor="jobs-state">State</Label>
            <Select id="jobs-state" name="state" defaultValue={query.state ?? ""}>
              <option value="">All states</option>
              {NIGERIAN_STATES.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.name}
                </option>
              ))}
            </Select>
          </div>
          <div className="flex items-center gap-3 sm:col-span-2 lg:col-span-1">
            <Button type="submit" className="w-full lg:w-auto">
              Search
            </Button>
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-700 sm:col-span-2 lg:col-span-4">
            <input type="checkbox" name="include_expired" value="true" defaultChecked={query.include_expired} className="size-4 accent-emerald-700" />
            Include closed openings
          </label>
        </form>

        <Alert tone="warning" className="mt-6" icon={<ShieldAlert aria-hidden />} title="Stay safe">
          Genuine employers never ask for payment to apply or to be shortlisted. Apply only through the official link on each
          update.
        </Alert>

        <p className="mt-8 text-sm text-slate-600" aria-live="polite">
          <span className="font-semibold text-navy-950">{result.total}</span> {result.total === 1 ? "post" : "posts"}
        </p>
        {result.items.length ? (
          <ul className="mt-4 grid auto-rows-fr gap-5 md:grid-cols-2 xl:grid-cols-3">
            {result.items.map((job) => (
              <li key={job.id} className="flex">
                <JobCard job={job} />
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState
            className="mt-4"
            icon={Newspaper}
            title={query.q || query.state ? "No posts match your search" : "No posts in this topic yet"}
            description={query.q || query.state ? "Try another keyword or state, or include closed openings to see recent history." : "New updates are added as official announcements are verified. Check back soon or browse all posts."}
            action={
              <Button asChild variant="outline">
                <Link href="/blog">All posts</Link>
              </Button>
            }
          />
        )}
        <div className="mt-10">
          <Pagination
            page={result.page}
            pageSize={result.page_size}
            total={result.total}
            basePath="/blog"
            params={{ q: query.q, category: query.category, state: query.state, include_expired: query.include_expired ? "true" : undefined }}
          />
        </div>
      </Container>
    </>
  );
}
