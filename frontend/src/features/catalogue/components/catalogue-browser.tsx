import { BookOpen, SearchX } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";
import { EmptyState } from "@/components/shared";
import { Pagination } from "@/components/shared/pagination";
import { Button } from "@/components/ui/button";
import { Container } from "@/components/ui/primitives";
import { listCategories, listEmployers, listInstitutions, listProducts } from "@/features/catalogue/api";
import type { ProductQuery, ProductSort } from "@/lib/api/types";
import { formatNaira } from "@/lib/utils";
import { ActiveFilters, CatalogueFilters, MobileFilters, SortSelect } from "./catalogue-filters";
import { ProductGrid } from "./product-card";

export type SearchParams = Record<string, string | string[] | undefined>;

const SORTS: ProductSort[] = ["-updated_at", "-published_at", "price_kobo", "-price_kobo", "title"];
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) || undefined;
const num = (v: string | undefined) => (v && /^\d+$/.test(v) ? Number(v) : undefined);

export function parseProductQuery(sp: SearchParams, lockedCategory?: string): ProductQuery {
  const sort = one(sp.sort) as ProductSort | undefined;
  return {
    q: one(sp.q)?.slice(0, 120),
    category: lockedCategory ?? one(sp.category),
    institution: one(sp.institution),
    employer: one(sp.employer),
    min_price_kobo: num(one(sp.min_price_kobo)),
    max_price_kobo: num(one(sp.max_price_kobo)),
    sort: sort && SORTS.includes(sort) ? sort : "-updated_at",
    page: Math.max(1, num(one(sp.page)) ?? 1),
    page_size: 12,
  };
}

export async function CatalogueBrowser({
  searchParams,
  basePath,
  lockedCategory,
}: {
  searchParams: SearchParams;
  basePath: string;
  lockedCategory?: string;
}) {
  const query = parseProductQuery(searchParams, lockedCategory);
  const [result, categories, institutions, employers] = await Promise.all([
    listProducts(query),
    listCategories(),
    listInstitutions(),
    listEmployers(),
  ]);
  const filterProps = { categories, institutions, employers, lockedCategory };
  const lockedName = lockedCategory ? categories.find((c) => c.slug === lockedCategory)?.name : undefined;

  const active: { key: string; label: string }[] = [];
  if (query.q) active.push({ key: "q", label: `“${query.q}”` });
  if (!lockedCategory && query.category)
    active.push({ key: "category", label: categories.find((c) => c.slug === query.category)?.name ?? query.category });
  if (query.institution)
    active.push({ key: "institution", label: institutions.find((i) => i.slug === query.institution)?.short_name ?? query.institution });
  if (query.employer) active.push({ key: "employer", label: employers.find((e) => e.slug === query.employer)?.name ?? query.employer });
  if (query.min_price_kobo !== undefined || query.max_price_kobo !== undefined)
    active.push({
      key: "price",
      label:
        query.max_price_kobo !== undefined
          ? `${formatNaira(query.min_price_kobo ?? 0)} – ${formatNaira(query.max_price_kobo)}`
          : `From ${formatNaira(query.min_price_kobo ?? 0)}`,
    });

  const linkParams = Object.fromEntries(Object.entries(searchParams).map(([k, v]) => [k, one(v)]));

  return (
    <Container className="py-8 lg:py-10">
      <div className="grid gap-8 lg:grid-cols-[15rem_1fr]">
        <Suspense>
          <CatalogueFilters {...filterProps} />
        </Suspense>
        <section aria-labelledby="results-heading" className="min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="results-heading" className="text-sm text-slate-600" aria-live="polite">
              <span className="font-semibold text-navy-950">{result.total}</span> material{result.total === 1 ? "" : "s"}
              {query.q ? ` for “${query.q}”` : ""}
            </h2>
            <div className="flex items-center gap-2">
              <Suspense>
                <MobileFilters {...filterProps} />
                <SortSelect />
              </Suspense>
            </div>
          </div>
          <Suspense>
            <div className="mt-3">
              <ActiveFilters labels={active} />
            </div>
          </Suspense>

          <div className="mt-6">
            {result.items.length ? (
              <ProductGrid products={result.items} />
            ) : (
              active.length ? (
                <EmptyState
                  icon={SearchX}
                  title="No materials match your filters"
                  description="Try a broader keyword, remove a filter, or tell us which exam you need — we publish new packs every week."
                  action={
                    <div className="flex flex-wrap justify-center gap-2">
                      <Button asChild variant="outline">
                        <Link href={basePath}>Clear all filters</Link>
                      </Button>
                      <Button asChild variant="ghost">
                        <Link href="/contact?topic=request">Request a material</Link>
                      </Button>
                    </div>
                  }
                />
              ) : (
                // A category page with nothing published yet: say so plainly rather than blaming filters.
                <EmptyState
                  icon={BookOpen}
                  title={`${lockedName ?? "New"} materials are on the way`}
                  description="We are preparing packs for this exam now. Browse what is already available, or tell us which exam you need and we will prioritise it."
                  action={
                    <div className="flex flex-wrap justify-center gap-2">
                      <Button asChild>
                        <Link href="/materials">Browse all materials</Link>
                      </Button>
                      <Button asChild variant="outline">
                        <Link href="/contact?topic=request">Request a material</Link>
                      </Button>
                    </div>
                  }
                />
              )
            )}
          </div>
          <div className="mt-10">
            <Pagination page={result.page} pageSize={result.page_size} total={result.total} basePath={basePath} params={linkParams} />
          </div>
        </section>
      </div>
    </Container>
  );
}

export function CatalogueSkeleton() {
  return (
    <Container className="py-8 lg:py-10" aria-busy>
      <span className="sr-only">Loading materials…</span>
      <div className="grid gap-8 lg:grid-cols-[15rem_1fr]">
        <div className="hidden h-96 animate-pulse rounded-lg bg-slate-100 lg:block" />
        <div>
          <div className="h-5 w-40 animate-pulse rounded bg-slate-200" />
          <ul className="product-grid mt-6">
            {Array.from({ length: 8 }, (_, i) => (
              <li key={i}>
                <div className="aspect-[5/7] animate-pulse rounded-md bg-slate-200" />
                <div className="mt-4 h-4 w-3/4 animate-pulse rounded bg-slate-200" />
                <div className="mt-2 h-4 w-1/2 animate-pulse rounded bg-slate-200" />
                <div className="mt-6 h-6 w-20 animate-pulse rounded bg-slate-200" />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Container>
  );
}
