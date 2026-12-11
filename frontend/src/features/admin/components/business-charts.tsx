"use client";

import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import * as React from "react";
import { cn, formatNaira } from "@/lib/utils";

/*
 * Business charts for the admin dashboard. Hand-drawn SVG/HTML (no chart library):
 * - one blue hue (#2a55d4, 6:1 on white) for every single-series chart, so magnitude never depends on colour;
 * - a fixed categorical order for parts of a whole, checked with the dataviz palette validator (lightness band, chroma,
 *   colour-blind separation, contrast ≥3:1 on white): blue, rose, amber, teal, violet, then grey for "Other";
 * - thin marks, 4px rounded data ends on the baseline, 2px gaps, a recessive grid, hover/focus tooltips and a table view.
 */

const SERIES = "#2a55d4";
export const CATEGORY_COLOURS = ["#2a55d4", "#d6457f", "#c27c0e", "#0b9a8d", "#7a4fd0"] as const;
const OTHER = "#8a91a8";

/** ₦1.2m / ₦45k / ₦900: for axis ticks and labels where space is short. */
export function nairaCompact(kobo: number): string {
  const n = kobo / 100;
  const abs = Math.abs(n);
  const fmt = (v: number, unit: string) => `₦${v.toFixed(v >= 10 || Number.isInteger(v) ? 0 : 1)}${unit}`;
  if (abs >= 1_000_000) return fmt(n / 1_000_000, "m");
  if (abs >= 1_000) return fmt(n / 1_000, "k");
  return `₦${Math.round(n)}`;
}

/** A rounded axis maximum with three evenly spaced ticks. */
function niceScale(max: number, floor: number): { top: number; ticks: number[] } {
  const raw = Math.max(max, floor);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s * 4 >= raw) ?? mag * 10;
  const top = Math.ceil(raw / step) * step;
  return { top, ticks: [0, top / 2, top] };
}

// ------------------------------------------------------------------------------------------------ stat tile
export function StatTile({ label, value, current, previous, periodLabel, note }: {
  label: string;
  value: string;
  current: number;
  previous: number;
  periodLabel: string;
  note?: string;
}) {
  let delta: React.ReactNode;
  if (previous === 0 && current === 0) {
    delta = <span className="inline-flex items-center gap-1 text-slate-600"><Minus className="size-3.5" aria-hidden /> No change</span>;
  } else if (previous === 0) {
    delta = <span className="inline-flex items-center gap-1 font-medium text-emerald-700"><ArrowUpRight className="size-3.5" aria-hidden /> New this period</span>;
  } else {
    const pct = ((current - previous) / previous) * 100;
    const up = pct >= 0;
    delta = (
      <span className={cn("inline-flex items-center gap-1 font-medium", up ? "text-emerald-700" : "text-red-700")}>
        {up ? <ArrowUpRight className="size-3.5" aria-hidden /> : <ArrowDownRight className="size-3.5" aria-hidden />}
        {up ? "+" : "−"}{Math.abs(pct).toFixed(Math.abs(pct) < 10 ? 1 : 0)}%
      </span>
    );
  }
  return (
    <div className="rounded-lg border border-border bg-white p-4 shadow-card">
      <p className="text-sm font-medium text-slate-600">{label}</p>
      <p className="mt-1.5 text-[26px] font-semibold leading-tight text-navy-950">{value}</p>
      <p className="mt-2 text-xs">
        {delta} <span className="text-slate-500">vs previous {periodLabel}</span>
      </p>
      {note ? <p className="mt-1 text-xs text-slate-500">{note}</p> : null}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ trend columns
export interface TrendPoint { key: string; label: string; longLabel: string; kobo: number; orders: number }

/** Revenue over time as columns (one hue, one axis), with orders in the tooltip and table. */
export function TrendChart({ points, caption }: { points: TrendPoint[]; caption: string }) {
  const [active, setActive] = React.useState<number | null>(null);
  const box = React.useRef<HTMLDivElement>(null);
  const [W, setW] = React.useState(640);
  React.useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => e && setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const { top, ticks } = niceScale(Math.max(0, ...points.map((p) => p.kobo)), 10_000_00);
  const H = W < 480 ? 200 : 240, left = 48, right = 6, bottom = 24, topPad = 8;
  const plotW = W - left - right, plotH = H - bottom - topPad;
  const slot = plotW / Math.max(1, points.length);
  const barW = Math.max(3, Math.min(36, slot - 2));
  const every = Math.ceil(points.length / Math.max(3, Math.floor(plotW / 64))); // a label every ~64px
  const y = (v: number) => topPad + plotH - (v / top) * plotH;

  return (
    <figure>
      <div ref={box} className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block h-auto w-full" role="img" aria-label={`${caption}. A table view follows.`}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} stroke="currentColor" className="text-slate-200" strokeWidth={1} />
              <text x={left - 8} y={y(t) + 4} textAnchor="end" className="fill-slate-600 text-[12px]">{nairaCompact(t)}</text>
            </g>
          ))}
          {points.map((p, i) => {
            const h = (p.kobo / top) * plotH;
            const x = left + i * slot + (slot - barW) / 2;
            const r = Math.min(4, barW / 2, h);
            const base = topPad + plotH;
            const path = `M${x},${base} V${base - h + r} Q${x},${base - h} ${x + r},${base - h} H${x + barW - r} Q${x + barW},${base - h} ${x + barW},${base - h + r} V${base} Z`;
            return (
              <g key={p.key}>
                {h > 0 ? <path d={path} fill={SERIES} opacity={active === null || active === i ? 1 : 0.35} /> : null}
                <rect
                  x={left + i * slot} y={topPad} width={slot} height={plotH} fill="transparent" tabIndex={0}
                  aria-label={`${p.longLabel}: ${formatNaira(p.kobo)}, ${p.orders} paid ${p.orders === 1 ? "order" : "orders"}`}
                  onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}
                  className="cursor-default outline-none"
                />
                {i % every === 0 ? (
                  <text x={left + i * slot + slot / 2} y={H - 6} textAnchor="middle" className="fill-slate-600 text-[11.5px]">{p.label}</text>
                ) : null}
              </g>
            );
          })}
        </svg>
        {active !== null && points[active] ? (
          <div
            className="pointer-events-none absolute top-0 z-10 -translate-x-1/2 rounded-md border border-border bg-white px-3 py-2 text-xs shadow-raised"
            style={{ left: `${Math.min(88, Math.max(12, ((left + (active + 0.5) * slot) / W) * 100))}%` }}
          >
            <p className="text-slate-600">{points[active].longLabel}</p>
            <p className="mt-0.5 text-sm font-semibold text-navy-950">{formatNaira(points[active].kobo)}</p>
            <p className="text-slate-600">{points[active].orders} paid {points[active].orders === 1 ? "order" : "orders"}</p>
          </div>
        ) : null}
      </div>
      <TableView
        head={["Period", "Revenue (₦)", "Paid orders"]}
        rows={points.map((p) => [p.longLabel, formatNaira(p.kobo).replace("₦", ""), String(p.orders)])}
      />
    </figure>
  );
}

// ------------------------------------------------------------------------------------------------ ranked bars
export interface RankedRow { key: string; name: string; value: number; display: string; detail?: string }

/** Ranked horizontal bars, largest first, one hue; each row names its bar and prints its value. */
export function RankedBars({ rows, empty, valueHeading, nameHeading }: { rows: RankedRow[]; empty: string; valueHeading: string; nameHeading: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <p className="py-8 text-center text-sm text-slate-600">{empty}</p>;
  return (
    <figure>
      <ul className="space-y-3.5">
        {rows.map((r) => (
          <li key={r.key} title={`${r.name}: ${r.display}${r.detail ? ` · ${r.detail}` : ""}`}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="min-w-0 truncate text-navy-900">{r.name}</span>
              <span className="shrink-0 font-semibold tabular-nums text-navy-950">{r.display}</span>
            </div>
            <div className="mt-1.5 h-2.5 rounded-full bg-slate-100" aria-hidden>
              <div className="h-full rounded-full" style={{ width: `${Math.max(1.5, (r.value / max) * 100)}%`, background: SERIES }} />
            </div>
            {r.detail ? <p className="mt-1 text-xs text-slate-500">{r.detail}</p> : null}
          </li>
        ))}
      </ul>
      <TableView head={[nameHeading, valueHeading]} rows={rows.map((r) => [r.name, r.display])} />
    </figure>
  );
}

// ------------------------------------------------------------------------------------------------ segmented bar
export interface Part { key: string; name: string; value: number; display: string }

/** One whole split into parts: a tall segmented bar (≤6 blocks, the tail folded into "Other") with a legend. */
export function SegmentedBar({ parts, label }: { parts: Part[]; label: string }) {
  const [active, setActive] = React.useState<number | null>(null);
  const sorted = [...parts].filter((p) => p.value > 0).sort((a, b) => b.value - a.value);
  const shown = sorted.length > 6 ? sorted.slice(0, 5) : sorted;
  if (sorted.length > 6) {
    const rest = sorted.slice(5).reduce((s, p) => s + p.value, 0);
    shown.push({ key: "other", name: "Other", value: rest, display: formatNaira(rest) });
  }
  const total = shown.reduce((s, p) => s + p.value, 0);
  if (!total) return <p className="py-8 text-center text-sm text-slate-600">No sales in this period yet.</p>;
  const colour = (i: number, p: Part) => (p.key === "other" ? OTHER : CATEGORY_COLOURS[i % CATEGORY_COLOURS.length]);
  const share = (v: number) => `${Math.round((v / total) * 100)}%`;

  return (
    <figure>
      <div className="relative">
        <div className="flex h-7 gap-0.5" role="img" aria-label={`${label}: ${shown.map((p) => `${p.name} ${p.display} (${share(p.value)})`).join(", ")}`}>
          {shown.map((p, i) => (
            <div
              key={p.key}
              tabIndex={0}
              onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)}
              className="flex items-center overflow-hidden rounded px-2 text-xs font-semibold text-white outline-none transition-opacity focus-visible:ring-2 focus-visible:ring-ring"
              style={{ width: `${(p.value / total) * 100}%`, background: colour(i, p), opacity: active === null || active === i ? 1 : 0.4 }}
            >
              {p.value / total >= 0.09 ? share(p.value) : null}
            </div>
          ))}
        </div>
        {active !== null && shown[active] ? (
          <div className="pointer-events-none absolute left-0 top-9 z-10 rounded-md border border-border bg-white px-3 py-2 text-xs shadow-raised">
            <p className="font-semibold text-navy-950">{shown[active].name}</p>
            <p className="text-slate-600">{shown[active].display} · {share(shown[active].value)} of revenue</p>
          </div>
        ) : null}
      </div>
      <ul className="mt-5 space-y-2.5">
        {shown.map((p, i) => (
          <li key={p.key} className="flex items-center gap-2.5 text-sm">
            <span className="size-3 shrink-0 rounded-sm" style={{ background: colour(i, p) }} aria-hidden />
            <span className="min-w-0 flex-1 truncate text-navy-900">{p.name}</span>
            <span className="shrink-0 tabular-nums text-slate-600">{share(p.value)}</span>
            <span className="w-24 shrink-0 text-right font-semibold tabular-nums text-navy-950">{p.display}</span>
          </li>
        ))}
      </ul>
    </figure>
  );
}

// ------------------------------------------------------------------------------------------------ table view
function TableView({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <details className="mt-3 text-sm">
      <summary className="cursor-pointer text-slate-600 hover:text-navy-950">Show as table</summary>
      <table className="mt-2 w-full text-left text-sm">
        <thead>
          <tr className="text-xs uppercase text-slate-600">
            {head.map((h, i) => <th key={h} scope="col" className={cn("py-1 font-semibold", i > 0 && "text-right")}>{h}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.join("|")} className="border-t border-border">
              {r.map((c, i) => <td key={i} className={cn("py-1", i > 0 && "text-right tabular-nums")}>{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
