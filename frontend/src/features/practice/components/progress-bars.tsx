import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import type { ProgressRow } from "../types";

export function ProgressBars({ rows, className, label }: { rows: ProgressRow[]; className?: string; label?: (row: ProgressRow) => ReactNode }) {
  return (
    <ul className={cn("space-y-4", className)}>
      {rows.map((r) => (
        <li key={r.id}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="font-medium text-navy-950">{label ? label(r) : r.name}</span>
            <span className="shrink-0 tabular-nums text-slate-600">{r.correct} of {r.answered} right ({r.percent}%)</span>
          </div>
          <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-slate-100" aria-hidden>
            <div className="h-full rounded-full bg-emerald-700" style={{ width: `${r.percent}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}
