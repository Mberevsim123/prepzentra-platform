import { Container } from "@/components/ui/primitives";

/** Shown instantly while a listing page (blog, scholarships, job updates) loads: the page's shape, never a blank screen. */
export function ListPageSkeleton({ label = "Loading…" }: { label?: string }) {
  return (
    <div aria-busy>
      <span className="sr-only">{label}</span>
      <div className="border-b border-slate-200 bg-slate-50">
        <Container className="py-10">
          <div className="h-4 w-32 animate-pulse rounded bg-slate-200" />
          <div className="mt-4 h-8 w-2/3 max-w-xl animate-pulse rounded bg-slate-200" />
          <div className="mt-3 h-4 w-1/2 max-w-lg animate-pulse rounded bg-slate-200" />
        </Container>
      </div>
      <Container className="py-8">
        <div className="flex gap-2">
          {Array.from({ length: 5 }, (_, i) => <div key={i} className="h-9 w-28 animate-pulse rounded-full bg-slate-100" />)}
        </div>
        <ul className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <li key={i} className="rounded-lg border border-slate-200 p-5">
              <div className="h-3 w-24 animate-pulse rounded bg-slate-200" />
              <div className="mt-3 h-5 w-5/6 animate-pulse rounded bg-slate-200" />
              <div className="mt-2 h-4 w-2/3 animate-pulse rounded bg-slate-100" />
              <div className="mt-5 h-4 w-1/3 animate-pulse rounded bg-slate-100" />
            </li>
          ))}
        </ul>
      </Container>
    </div>
  );
}
