"use client";

import { AlertTriangle, ArrowRight, RefreshCw } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Alert, Card, Select, Skeleton } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { AuditRecord, Report } from "@/lib/api/types";
import { ROLE_LABELS, type RoleName } from "@/lib/permissions";
import { formatDateTime, formatNaira, humanize, nigeriaDay, nigeriaHour } from "@/lib/utils";
import * as api from "../api";
import { AgentsDashboardCard } from "./agents-platform";
import {
  AdminHeader, DataTable, Drawer, DrawerSection, FilterSelect, JsonBlock, KeyValues, Mono, Pager, SearchBox, shortId, StatusPill, Toolbar, useAction, useList, useLoad,
} from "../components/kit";
import { RankedBars, SegmentedBar, StatTile, TrendChart, type TrendPoint } from "../components/business-charts";

// ================================================================================================ dashboard
const isMoney = (k: string) => k.endsWith("_kobo");
const label = (k: string) => humanize(k.replace(/_kobo$/, "").replace(/_30d$/, " (30 days)").replace(/_24h$/, " (24 h)"));

/** Where each dashboard figure leads, and the permission needed to follow it. */
const LINKS: Record<string, { href: string; perm: Parameters<ReturnType<typeof useSession>["can"]>[0] }> = {
  pending_payments: { href: "/admin/payments", perm: "payments.read_all" },
  refunds_pending: { href: "/admin/refunds", perm: "payments.read_all" },
  open_reconciliation_cases: { href: "/admin/reconciliation", perm: "payments.reconcile" },
  awaiting_review: { href: "/admin/review-queue", perm: "products.read" },
  drafts: { href: "/admin/products", perm: "products.read" },
  watermarks_pending: { href: "/admin/entitlements", perm: "entitlements.read" },
  open: { href: "/admin/support", perm: "support.manage" },
  outbox_failed: { href: "/admin/operations", perm: "operations.manage" },
};
const ATTENTION = new Set(["pending_payments", "refunds_pending", "open_reconciliation_cases", "awaiting_review", "watermarks_pending", "open", "outbox_failed"]);

const DAY_MS = 86_400_000;
const isoDay = (t: number) => new Date(t).toISOString().slice(0, 10);
const fmtDay = (t: number, o: Intl.DateTimeFormatOptions) => new Date(t).toLocaleDateString("en-GB", { ...o, timeZone: "UTC" });

/**
 * Revenue trend for the chosen period, ending today (Nigeria time). The backend lists only days that had payments, so
 * missing days are ₦0. Up to 31 days: one column per day; 90 days: per week; a year: per month.
 */
function trendPoints(daily: Report["daily"], days: number): TrendPoint[] {
  const byDay = new Map(daily.map((d) => [d.day.slice(0, 10), d]));
  const [y = 1970, m = 1, dd = 1] = nigeriaDay().split("-").map(Number);
  const today = Date.UTC(y, m - 1, dd);
  const span = Math.min(days, 366);
  const sum = (from: number, to: number) => {
    let kobo = 0, orders = 0;
    for (let t = from; t <= to; t += DAY_MS) {
      const d = byDay.get(isoDay(t));
      if (d) { kobo += d.gross_kobo; orders += d.payments; }
    }
    return { kobo, orders };
  };
  if (span <= 31) {
    return Array.from({ length: span }, (_, i) => {
      const t = today - (span - 1 - i) * DAY_MS;
      return { key: isoDay(t), label: fmtDay(t, { day: "numeric", month: "short" }), longLabel: fmtDay(t, { weekday: "short", day: "numeric", month: "short", year: "numeric" }), ...sum(t, t) };
    });
  }
  if (span <= 120) {
    const weeks = Math.ceil(span / 7);
    return Array.from({ length: weeks }, (_, i) => {
      const end = today - (weeks - 1 - i) * 7 * DAY_MS;
      const start = end - 6 * DAY_MS;
      return { key: isoDay(start), label: fmtDay(start, { day: "numeric", month: "short" }), longLabel: `Week of ${fmtDay(start, { day: "numeric", month: "short" })} – ${fmtDay(end, { day: "numeric", month: "short", year: "numeric" })}`, ...sum(start, end) };
    });
  }
  return Array.from({ length: 12 }, (_, i) => {
    const start = Date.UTC(y, m - 1 - (11 - i), 1);
    const end = Math.min(today, Date.UTC(y, m - (11 - i), 0));
    return { key: isoDay(start), label: fmtDay(start, { month: "short" }), longLabel: fmtDay(start, { month: "long", year: "numeric" }), ...sum(start, end) };
  });
}

const PERIOD_LABEL: Record<number, string> = { 7: "7 days", 30: "30 days", 90: "90 days", 365: "12 months" };

function SalesPerformance({ r, days }: { r: Report; days: number }) {
  const period = PERIOD_LABEL[days] ?? `${days} days`;
  const prev = r.previous ?? { paid_orders: 0, gross_kobo: 0, refunded_kobo: 0, net_kobo: 0 };
  const aov = r.paid_orders ? Math.round(r.gross_kobo / r.paid_orders) : 0;
  const prevAov = prev.paid_orders ? Math.round(prev.gross_kobo / prev.paid_orders) : 0;
  const points = trendPoints(r.daily, days);
  const grain = days <= 31 ? "day" : days <= 120 ? "week" : "month";
  const totalOrders = Object.values(r.orders_by_status).reduce((a, b) => a + b, 0);
  const paidLike = (r.orders_by_status.PAID ?? 0) + (r.orders_by_status.PARTIALLY_REFUNDED ?? 0) + (r.orders_by_status.REFUNDED ?? 0);
  const statusRows = Object.entries(r.orders_by_status)
    .map(([k, n]) => ({ key: k, name: humanize(k.toLowerCase()), value: n, display: String(n), detail: totalOrders ? `${Math.round((n / totalOrders) * 100)}% of orders placed` : undefined }))
    .sort((a, b) => b.value - a.value);

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Gross revenue" value={formatNaira(r.gross_kobo)} current={r.gross_kobo} previous={prev.gross_kobo} periodLabel={period} />
        <StatTile label="Net revenue" value={formatNaira(r.net_kobo)} current={r.net_kobo} previous={prev.net_kobo} periodLabel={period} note={r.refunded_kobo ? `After ${formatNaira(r.refunded_kobo)} refunded` : "No refunds"} />
        <StatTile label="Paid orders" value={String(r.paid_orders)} current={r.paid_orders} previous={prev.paid_orders} periodLabel={period} />
        <StatTile label="Average order value" value={formatNaira(aov)} current={aov} previous={prevAov} periodLabel={period} />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card className="min-w-0 p-5 xl:col-span-2">
          <h3 className="text-base font-semibold text-navy-950">Revenue by {grain}</h3>
          <p className="text-sm text-slate-600">Confirmed payments, last {period} · hover a column for orders</p>
          <div className="mt-4"><TrendChart points={points} caption={`Revenue by ${grain}, last ${period}`} /></div>
        </Card>
        <Card className="min-w-0 p-5">
          <h3 className="text-base font-semibold text-navy-950">Revenue by category</h3>
          <p className="text-sm text-slate-600">Share of paid sales, last {period}</p>
          <div className="mt-5">
            <SegmentedBar label="Revenue by category" parts={(r.by_category ?? []).map((c) => ({ key: c.category, name: c.category, value: c.revenue_kobo, display: formatNaira(c.revenue_kobo) }))} />
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card className="min-w-0 p-5">
          <h3 className="text-base font-semibold text-navy-950">Top materials by revenue</h3>
          <p className="text-sm text-slate-600">Best sellers, last {period}</p>
          <div className="mt-5">
            <RankedBars
              nameHeading="Material" valueHeading="Revenue (₦)" empty="No sales in this period yet."
              rows={(r.top_products ?? []).map((p) => ({ key: p.product_id, name: p.title, value: p.revenue_kobo, display: formatNaira(p.revenue_kobo), detail: `${p.units} ${p.units === 1 ? "sale" : "sales"}` }))}
            />
          </div>
        </Card>
        <Card className="min-w-0 p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h3 className="text-base font-semibold text-navy-950">Orders by status</h3>
              <p className="text-sm text-slate-600">Orders placed, last {period}</p>
            </div>
            <div className="text-right">
              <p className="text-xs font-medium text-slate-600">Checkout conversion</p>
              <p className="text-xl font-semibold text-navy-950">{totalOrders ? `${Math.round((paidLike / totalOrders) * 100)}%` : "—"}</p>
            </div>
          </div>
          <div className="mt-5">
            <RankedBars nameHeading="Status" valueHeading="Orders" empty="No orders placed in this period yet." rows={statusRows} />
          </div>
        </Card>
      </div>
    </>
  );
}

export function DashboardSection() {
  const { can, user } = useSession();
  const dash = useLoad(api.dashboard, []);
  const [days, setDays] = React.useState(30);
  const reports = useLoad(() => (can("reports.read") ? api.reports(days) : Promise.resolve(null)), [days]);
  const r = reports.data;

  const groups = Object.entries(dash.data ?? {}).filter(([, v]) => v && Object.keys(v).length) as [string, Record<string, number>][];
  const attention = groups.flatMap(([, v]) => Object.entries(v)).filter(([k, n]) => ATTENTION.has(k) && n > 0);

  return (
    <>
      <AdminHeader title={`Good ${nigeriaHour() < 12 ? "morning" : nigeriaHour() < 17 ? "afternoon" : "evening"}${user?.full_name ? `, ${user.full_name.split(" ")[0]}` : ""}`} description="What needs attention and how the platform is doing." actions={<Button variant="outline" onClick={() => { dash.reload(); reports.reload(); }}><RefreshCw /> Refresh</Button>} />
      {dash.error ? <Alert tone="danger" className="mb-6">Couldn't load the dashboard.</Alert> : null}
      <AgentsDashboardCard />

      {attention.length ? (
        <Card className="mb-6 p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-navy-950"><AlertTriangle className="size-4 text-amber-700" aria-hidden /> Needs attention</h2>
          <ul className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {attention.map(([k, n]) => {
              const link = LINKS[k];
              const body = <><span className="text-2xl font-bold tabular-nums text-navy-950">{n}</span><span className="text-sm text-slate-700">{label(k)}</span></>;
              return (
                <li key={k}>
                  {link && can(link.perm) ? (
                    <Link href={link.href} className="flex items-center gap-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 hover:border-amber-300">{body}<ArrowRight className="ml-auto size-4 text-slate-500" aria-hidden /></Link>
                  ) : <div className="flex items-center gap-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2">{body}</div>}
                </li>
              );
            })}
          </ul>
        </Card>
      ) : null}

      {can("reports.read") ? (
        <section className="mb-8" aria-labelledby="sales-heading">
          <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 id="sales-heading" className="text-lg font-semibold text-navy-950">Sales performance</h2>
              <p className="text-sm text-slate-600">Confirmed payments only, compared with the previous period of the same length</p>
            </div>
            <Select aria-label="Report period" value={String(days)} onChange={(e) => setDays(Number(e.target.value))} className="h-9 w-40 bg-white">
              <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="90">Last 90 days</option><option value="365">Last 12 months</option>
            </Select>
          </div>
          {reports.error ? <Alert tone="danger">Couldn&apos;t load sales figures.</Alert> : reports.loading && !r ? (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-28" />)}<Skeleton className="h-72 sm:col-span-2 xl:col-span-4" /></div>
          ) : r ? <SalesPerformance r={r} days={days} /> : null}
        </section>
      ) : null}

      <h2 className="mb-3 text-lg font-semibold text-navy-950">Platform at a glance</h2>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {dash.loading && !groups.length ? Array.from({ length: 3 }, (_, i) => <Skeleton key={i} className="h-40" />) : groups.map(([g, values]) => (
          <Card key={g} className="p-5">
            <h2 className="text-sm font-semibold text-navy-950">{humanize(g)}</h2>
            <dl className="mt-3 space-y-2 text-sm">
              {Object.entries(values).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-3">
                  <dt className="text-slate-600">{label(k)}</dt>
                  <dd className="font-semibold tabular-nums text-navy-950">{isMoney(k) ? formatNaira(v) : v}</dd>
                </div>
              ))}
            </dl>
          </Card>
        ))}
      </div>
    </>
  );
}

// ================================================================================================ roles
export function RolesSection() {
  const roles = useLoad(api.listRoles, []);
  const all = [...new Set(roles.data?.flatMap((r) => r.permissions) ?? [])].sort();
  return (
    <>
      <AdminHeader title="Roles & permissions" description="The super admin holds every permission and is the only one who can grant or change super admin. Other roles follow least privilege; assign them from a user's record." />
      {roles.error ? <Alert tone="danger">Couldn't load roles.</Alert> : null}
      {roles.loading ? <Skeleton className="h-96 w-full" /> : (
        <div className="overflow-x-auto rounded-lg border border-border bg-white">
          <table className="w-full min-w-[56rem] text-sm">
            <caption className="sr-only">Permission matrix</caption>
            <thead className="sticky top-0 border-b border-border bg-slate-50">
              <tr>
                <th scope="col" className="px-4 py-2.5 text-left text-xs font-semibold uppercase tracking-wide text-slate-600">Permission</th>
                {roles.data?.map((r) => <th key={r.name} scope="col" className="px-3 py-2.5 text-center text-xs font-semibold text-slate-700" title={r.description ?? undefined}>{ROLE_LABELS[r.name as RoleName] ?? r.name}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {all.map((p) => (
                <tr key={p} className="hover:bg-slate-50">
                  <th scope="row" className="px-4 py-2 text-left font-normal"><Mono>{p}</Mono></th>
                  {roles.data?.map((r) => (
                    <td key={r.name} className="px-3 py-2 text-center">
                      {r.permissions.includes(p) ? <span className="inline-block size-2.5 rounded-full bg-emerald-700" role="img" aria-label="Granted" /> : <span className="sr-only">Not granted</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

// ================================================================================================ audit
export function AuditSection() {
  const list = useList((q) => api.auditLog(q), { action: "", resource_type: "" });
  const [selected, setSelected] = React.useState<AuditRecord | null>(null);
  return (
    <>
      <AdminHeader title="Audit log" description="Append-only record of security-relevant and administrative actions." />
      <Toolbar>
        <SearchBox label="Filter by action" placeholder="Action, e.g. refund.approved" value={list.filters.action} onChange={(v) => list.setFilter("action", v)} />
        <FilterSelect label="Resource" value={list.filters.resource_type} onChange={(v) => list.setFilter("resource_type", v)} options={["auth", "user", "role", "product", "job", "page", "payment", "refund", "order", "entitlement", "discount"]} />
      </Toolbar>
      <DataTable caption="Audit records" rows={list.data?.items} loading={list.loading} error={list.error} onRetry={list.reload} onRowClick={setSelected}
        columns={[
          { header: "When", cell: (a) => formatDateTime(a.timestamp) },
          { header: "Action", cell: (a) => <Mono>{a.action}</Mono> },
          { header: "Actor", cell: (a) => <Mono>{shortId(a.actor_id)}</Mono> },
          { header: "Resource", cell: (a) => (a.resource_type ? `${a.resource_type} ${shortId(a.resource_id)}` : "—") },
          { header: "Outcome", cell: (a) => <StatusPill status={a.outcome} /> },
        ]} />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected?.action ?? ""}>
        {selected ? (
          <>
            <DrawerSection title="Record"><KeyValues items={[["When", formatDateTime(selected.timestamp)], ["Outcome", selected.outcome], ["Actor", <Mono key="a">{selected.actor_id ?? "system"}</Mono>], ["Resource", `${selected.resource_type ?? "—"} ${selected.resource_id ?? ""}`], ["Correlation ID", <Mono key="c">{selected.correlation_id ?? "—"}</Mono>]]} /></DrawerSection>
            <DrawerSection title="Details"><JsonBlock value={selected.details} /></DrawerSection>
          </>
        ) : null}
      </Drawer>
    </>
  );
}

// ================================================================================================ operations
export function OperationsSection() {
  const summary = useLoad(api.operationsSummary, []);
  const list = useList((q) => api.outboxEvents(q), { status: "" });
  const { exec, busy } = useAction();
  return (
    <>
      <AdminHeader title="Background jobs" description="Queued work (receipts, emails, watermarking, reconciliation). Failed jobs can be retried safely; handlers are idempotent." actions={<Button variant="outline" onClick={() => { summary.reload(); list.reload(); }}><RefreshCw /> Refresh</Button>} />
      {summary.data ? <Card className="mb-6 p-5"><JsonBlock value={summary.data} /></Card> : summary.loading ? <Skeleton className="mb-6 h-24" /> : null}
      <Toolbar><FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["PENDING", "PROCESSING", "DONE", "FAILED"]} /></Toolbar>
      <DataTable caption="Outbox events" rows={list.data?.items} loading={list.loading} error={list.error} onRetry={list.reload}
        columns={[
          { header: "Created", cell: (e) => formatDateTime(e.created_at) },
          { header: "Job", cell: (e) => <Mono>{e.event_type}</Mono> },
          { header: "Attempts", cell: (e) => e.attempts },
          { header: "Last error", cell: (e) => (e.last_error ? <span className="text-red-700">{e.last_error}</span> : "—") },
          { header: "Status", cell: (e) => <StatusPill status={e.status} /> },
          { header: "", align: "right", cell: (e) => e.status === "FAILED" ? <Button size="sm" variant="outline" loading={busy === e.id} onClick={async () => { if (await exec(e.id, () => api.retryOutboxEvent(e.id), "Queued for retry.")) list.reload(); }}><RefreshCw /> Retry</Button> : null },
        ]} />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

