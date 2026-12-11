"use client";

import { SlidersHorizontal, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTrigger } from "@/components/ui/overlays";
import { Field, Input, Select } from "@/components/ui/primitives";
import type { Category, Employer, Institution } from "@/lib/api/types";

const PRICE_BANDS = [
  { value: "", label: "Any price" },
  { value: "0-300000", label: "Up to ₦3,000" },
  { value: "300000-450000", label: "₦3,000 – ₦4,500" },
  { value: "450000-", label: "₦4,500 and above" },
];

export const SORTS = [
  { value: "-published_at", label: "Recently updated" },
  { value: "price_kobo", label: "Price: low to high" },
  { value: "-price_kobo", label: "Price: high to low" },
  { value: "title", label: "Title A–Z" },
];

interface FilterOptions {
  categories: Category[];
  institutions: Institution[];
  employers: Employer[];
  /** Hide the category selector on category landing pages (/nursing, /aptitude-tests). */
  lockedCategory?: string;
}

/** URL-driven filters: shareable, back-button friendly and rendered on the server for SEO. */
function useFilterParams() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const [pending, startTransition] = React.useTransition();

  const update = React.useCallback(
    (changes: Record<string, string | null>) => {
      const next = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(changes)) {
        if (v) next.set(k, v);
        else next.delete(k);
      }
      next.delete("page"); // any filter change returns to page 1
      startTransition(() => router.push(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false }));
    },
    [params, pathname, router],
  );
  return { params, update, pending };
}

function FilterFields({ categories, institutions, employers, lockedCategory }: FilterOptions) {
  const { params, update } = useFilterParams();
  const [q, setQ] = React.useState(params.get("q") ?? "");
  React.useEffect(() => setQ(params.get("q") ?? ""), [params]);

  const category = lockedCategory ?? params.get("category") ?? "";
  const showInstitutions = !category || category === "school-of-nursing";
  const showEmployers = !category || category !== "school-of-nursing";
  const price = (() => {
    const min = params.get("min_price_kobo") ?? "";
    const max = params.get("max_price_kobo") ?? "";
    return min || max ? `${min}-${max}` : "";
  })();

  return (
    <div className="space-y-5">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          update({ q: q.trim() || null });
        }}
      >
        <Field id="filter-q" label="Keyword">
          <Input id="filter-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. LUTH, NNPC, CBT" />
        </Field>
      </form>

      {!lockedCategory ? (
        <Field id="filter-category" label="Category">
          <Select id="filter-category" value={category} onChange={(e) => update({ category: e.target.value || null, institution: null, employer: null })}>
            <option value="">All categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.slug}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      {showInstitutions ? (
        <Field id="filter-institution" label="School of nursing">
          <Select id="filter-institution" value={params.get("institution") ?? ""} onChange={(e) => update({ institution: e.target.value || null })}>
            <option value="">All schools</option>
            {institutions.map((i) => (
              <option key={i.id} value={i.slug}>
                {i.short_name ? `${i.short_name} — ${i.name.replace(/^School of Nursing,?\s*/i, "")}` : i.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      {showEmployers ? (
        <Field id="filter-employer" label="Employer">
          <Select id="filter-employer" value={params.get("employer") ?? ""} onChange={(e) => update({ employer: e.target.value || null })}>
            <option value="">All employers</option>
            {employers.map((em) => (
              <option key={em.id} value={em.slug}>
                {em.name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      <Field id="filter-price" label="Price">
        <Select
          id="filter-price"
          value={price}
          onChange={(e) => {
            const [min, max] = e.target.value.split("-");
            update({ min_price_kobo: min || null, max_price_kobo: max || null });
          }}
        >
          {PRICE_BANDS.map((b) => (
            <option key={b.label} value={b.value}>
              {b.label}
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}

export function CatalogueFilters(props: FilterOptions) {
  return (
    <aside aria-label="Filters" className="hidden lg:block">
      <div className="sticky top-24 rounded-lg border border-border bg-white p-5">
        <h2 className="mb-4 text-sm font-semibold text-navy-950">Filter materials</h2>
        <FilterFields {...props} />
      </div>
    </aside>
  );
}

export function MobileFilters(props: FilterOptions) {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm" className="lg:hidden">
          <SlidersHorizontal /> Filters
        </Button>
      </SheetTrigger>
      <SheetContent title="Filter materials" side="left">
        <div className="p-5">
          <FilterFields {...props} />
          <SheetClose asChild>
            <Button className="mt-6 w-full">Show results</Button>
          </SheetClose>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function SortSelect() {
  const { params, update } = useFilterParams();
  return (
    <div className="flex items-center gap-2">
      <label htmlFor="sort" className="whitespace-nowrap text-sm text-slate-600">
        Sort by
      </label>
      <Select id="sort" className="h-9 w-44 text-sm" value={params.get("sort") ?? "-published_at"} onChange={(e) => update({ sort: e.target.value })}>
        {SORTS.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </Select>
    </div>
  );
}

/** Removable chips for the active filters. */
export function ActiveFilters({ labels }: { labels: { key: string; label: string }[] }) {
  const { update } = useFilterParams();
  if (!labels.length) return null;
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label="Active filters">
      {labels.map((f) => (
        <li key={f.key}>
          <button
            type="button"
            onClick={() => update(f.key === "price" ? { min_price_kobo: null, max_price_kobo: null } : { [f.key]: null })}
            className="inline-flex items-center gap-1.5 rounded-full border border-sun-300 bg-sun-50 py-1 pl-3 pr-2 text-sm font-medium text-navy-900 hover:bg-sun-100"
          >
            {f.label}
            <X className="size-3.5" aria-hidden />
            <span className="sr-only">Remove filter</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
