import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { cn } from "@/lib/utils";

/** Link-based pagination (crawlable, works without JavaScript). */
export function Pagination({
  page,
  pageSize,
  total,
  basePath,
  params,
}: {
  page: number;
  pageSize: number;
  total: number;
  basePath: string;
  params: Record<string, string | undefined>;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages <= 1) return null;
  const href = (p: number) => {
    const q = new URLSearchParams(Object.entries(params).filter((e): e is [string, string] => !!e[1]));
    if (p > 1) q.set("page", String(p));
    else q.delete("page");
    return `${basePath}${q.size ? `?${q}` : ""}`;
  };
  const item = "flex h-10 min-w-10 items-center justify-center rounded-md border px-3 text-sm font-medium";
  return (
    <nav aria-label="Pagination" className="flex items-center justify-center gap-1.5">
      {page > 1 ? (
        <Link href={href(page - 1)} className={cn(item, "border-slate-300 hover:bg-slate-50")} rel="prev">
          <ChevronLeft className="size-4" aria-hidden />
          <span className="sr-only sm:not-sr-only sm:ml-1">Previous</span>
        </Link>
      ) : null}
      {Array.from({ length: pages }, (_, i) => i + 1).map((p) => (
        <Link
          key={p}
          href={href(p)}
          aria-current={p === page ? "page" : undefined}
          className={cn(item, p === page ? "border-sun-500 bg-sun-400 font-semibold text-navy-950" : "border-slate-300 hover:border-sun-400 hover:bg-sun-50")}
        >
          {p}
        </Link>
      ))}
      {page < pages ? (
        <Link href={href(page + 1)} className={cn(item, "border-slate-300 hover:bg-slate-50")} rel="next">
          <span className="sr-only sm:not-sr-only sm:mr-1">Next</span>
          <ChevronRight className="size-4" aria-hidden />
        </Link>
      ) : null}
    </nav>
  );
}
