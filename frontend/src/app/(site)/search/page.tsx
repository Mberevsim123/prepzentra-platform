import { BriefcaseBusiness, FileText, SearchX } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { EmptyState, PageHeader, Price } from "@/components/shared";
import { Pagination } from "@/components/shared/pagination";
import { Button } from "@/components/ui/button";
import { Badge, Card, Container, Input } from "@/components/ui/primitives";
import { search } from "@/features/content/api";
import { cn } from "@/lib/utils";

export const metadata: Metadata = { title: "Search", robots: { index: false } };

type SP = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";
const TYPES = [
  { value: "all", label: "Everything" },
  { value: "products", label: "Study materials" },
  { value: "jobs", label: "Job updates" },
] as const;

export default async function SearchPage({ searchParams }: { searchParams: Promise<SP> }) {
  const sp = await searchParams;
  const q = one(sp.q).trim().slice(0, 120);
  const type = (TYPES.find((t) => t.value === one(sp.type))?.value ?? "all") as (typeof TYPES)[number]["value"];
  const page = Math.max(1, Number(one(sp.page)) || 1);
  const result = q ? await search(q, type, page) : null;

  return (
    <>
      <PageHeader breadcrumbs={[{ label: "Home", href: "/" }, { label: "Search" }]} title={q ? `Results for “${q}”` : "Search"} />
      <Container className="py-8 lg:py-10">
        <form action="/search" role="search" className="flex max-w-2xl gap-2">
          <label htmlFor="search-q" className="sr-only">Search</label>
          <Input id="search-q" name="q" type="search" defaultValue={q} placeholder="Exam, school, employer or job" />
          {type !== "all" ? <input type="hidden" name="type" value={type} /> : null}
          <Button type="submit">Search</Button>
        </form>
        {q ? (
          <nav aria-label="Result type" className="mt-6 flex gap-2">
            {TYPES.map((t) => (
              <Link
                key={t.value}
                href={`/search?q=${encodeURIComponent(q)}${t.value === "all" ? "" : `&type=${t.value}`}`}
                aria-current={t.value === type ? "page" : undefined}
                className={cn(
                  "rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
                  t.value === type ? "border-sun-500 bg-sun-400 font-semibold text-navy-950" : "border-border bg-white text-slate-700 hover:border-sun-400 hover:bg-sun-50",
                )}
              >
                {t.label}
              </Link>
            ))}
          </nav>
        ) : null}

        {!result ? (
          <p className="mt-8 text-slate-600">Type what you're preparing for — for example “UCH nursing”, “NNPC aptitude” or “Lagos nurse”.</p>
        ) : result.items.length ? (
          <>
            <p className="mt-6 text-sm text-slate-600" aria-live="polite">{result.total} result{result.total === 1 ? "" : "s"}</p>
            <ul className="mt-3 space-y-3">
              {result.items.map((hit) => {
                const isJob = hit.type === "job";
                const Icon = isJob ? BriefcaseBusiness : FileText;
                return (
                  <li key={`${hit.type}-${hit.id}`}>
                    <Card className="relative flex gap-4 p-4 transition-colors hover:border-navy-300">
                      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-md", isJob ? "bg-navy-50 text-navy-700" : "bg-emerald-50 text-emerald-800")}>
                        <Icon className="size-5" aria-hidden />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge tone={isJob ? "navy" : "success"}>{isJob ? "Job update" : "Study material"}</Badge>
                        </div>
                        <Link href={isJob ? `/jobs/${hit.slug}` : `/materials/${hit.slug}`} className="mt-1 block font-semibold text-navy-950 after:absolute after:inset-0 hover:underline underline-offset-4">
                          {hit.title}
                        </Link>
                        {hit.summary ? <p className="mt-1 line-clamp-2 text-sm text-slate-600">{hit.summary}</p> : null}
                      </div>
                      {hit.price_kobo != null ? <Price kobo={hit.price_kobo} className="shrink-0" /> : null}
                    </Card>
                  </li>
                );
              })}
            </ul>
            <div className="mt-8">
              <Pagination page={result.page} pageSize={result.page_size} total={result.total} basePath="/search" params={{ q, type: type === "all" ? undefined : type }} />
            </div>
          </>
        ) : (
          <EmptyState
            className="mt-8"
            icon={SearchX}
            title="No matches"
            description="Check the spelling, or try a broader term like the school or employer name."
            action={<Button asChild variant="outline"><Link href="/materials">Browse all materials</Link></Button>}
          />
        )}
      </Container>
    </>
  );
}
