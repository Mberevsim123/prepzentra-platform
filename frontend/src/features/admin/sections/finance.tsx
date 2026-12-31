"use client";

import { BadgeCheck, CheckCircle2, Gift, MoreVertical, Pencil, Plus, RefreshCw, RotateCcw, Scale, ShieldOff, XCircle } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/overlays";
import { Alert } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { Discount, Order, Payment, Receipt, ReconciliationCase, Refund, WebhookEvent } from "@/lib/api/types";
import { idempotencyKeyFor, settleIdempotencyKey } from "@/lib/idempotency";
import { formatAmount, formatDate, formatDateTime, formatNaira, toNigeriaInput } from "@/lib/utils";
import * as api from "../api";
import {
  AdminHeader, DataTable, DeleteButton, Drawer, DrawerSection, FilterSelect, FormDialog, JsonBlock, KeyValues, Mono, nairaToKobo, Pager,
  SearchBox, SecurityNote, shortId, StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";

const money = (kobo: number | null | undefined) => (kobo == null ? "—" : formatNaira(kobo, { exact: true }));

/**
 * Runs a financial write with an idempotency key scoped to the logical operation. The key survives a retry after
 * a timeout or a step-up prompt, and is discarded only after a definite answer.
 */
async function withKey<T>(operation: string, fn: (key: string) => Promise<T>): Promise<T> {
  const key = idempotencyKeyFor(operation);
  try {
    const result = await fn(key);
    settleIdempotencyKey(operation);
    return result;
  } catch (e) {
    const unknown = (e as { outcomeUnknown?: boolean }).outcomeUnknown;
    const stepUp = (e as { code?: string }).code === "STEP_UP_REQUIRED";
    if (!unknown && !stepUp) settleIdempotencyKey(operation);
    throw e;
  }
}

// ================================================================================================ orders
export function OrdersSection() {
  const list = useList((q) => api.listOrders(q), { status: "", reference: "" });
  const [selected, setSelected] = React.useState<Order | null>(null);
  return (
    <>
      <AdminHeader title="Orders" description="Every checkout. Totals are snapshots taken by the server at checkout time." />
      <Toolbar>
        <SearchBox label="Search by order reference" placeholder="Order reference (e.g. PZ7K3M9Q)" value={list.filters.reference} onChange={(v) => list.setFilter("reference", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["PENDING_PAYMENT", "PAID", "CANCELLED", "EXPIRED", "PARTIALLY_REFUNDED", "REFUNDED"]} />
      </Toolbar>
      <DataTable
        caption="Orders"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={setSelected}
        columns={[
          { header: "Reference", cell: (o) => <Mono>{o.order_reference}</Mono> },
          { header: "Created", cell: (o) => formatDateTime(o.created_at) },
          { header: "Items", cell: (o) => (o.subscription ? "Practice plan" : (o.items?.length ?? 0)) },
          { header: "Status", cell: (o) => <StatusPill status={o.status} /> },
          { header: "Total (₦)", align: "right", cell: (o) => <span className="font-semibold tabular-nums">{formatAmount(o.total_kobo)}</span> },
          { header: "Actions", srHeader: true, align: "right", className: "w-12", cell: (o) => <OrderActions order={o} onChanged={list.reload} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected ? `Order ${selected.order_reference}` : ""}>
        {selected ? <OrderDetail id={selected.id} onChanged={list.reload} /> : null}
      </Drawer>
    </>
  );
}

/**
 * What staff can do with an order: Complete (asks Paystack first; the super admin can then record an offline
 * payment), Grant access (materials to the customer's library at no charge), Revoke access, Cancel (unpaid only).
 * Shown as a ⋮ menu on each row and as buttons in the order panel.
 */
function OrderActions({ order, onChanged, layout = "menu" }: { order: Order; onChanged: () => void; layout?: "menu" | "buttons" }) {
  const { can, user } = useSession();
  const owner = !!user?.roles.includes("super_admin");
  const { exec, busy } = useAction();
  const offline = useDialog();
  const grant = useDialog();
  const revoke = useDialog();
  const cancel = useDialog();
  const unpaid = ["PENDING_PAYMENT", "EXPIRED", "CANCELLED"].includes(order.status);
  const canComplete = unpaid && can("orders.manage") && can("payments.reconcile");
  const canAccess = can("entitlements.manage") && !order.subscription; // materials only; plans are ended under Practice plans
  const canCancel = order.status === "PENDING_PAYMENT" && can("orders.manage");
  if (!canComplete && !canAccess && !canCancel) return layout === "buttons" ? <p className="text-sm text-slate-600">No actions available for your role.</p> : null;

  const complete = async () => {
    const r = await exec("complete", () => api.completeOrder(order.id, {}));
    if (!r) return;
    if (r.outcome === "verified") {
      toast.success("Paystack confirmed the payment. The order is paid and the customer has access.");
      onChanged();
    } else if (owner) {
      offline.open(true);
    } else {
      toast.info("Paystack has no successful payment for this order. Ask the super admin to record an offline payment.");
    }
  };

  const items: { key: string; label: string; icon: React.ElementType; onSelect: () => void; danger?: boolean }[] = [
    ...(canComplete ? [{ key: "complete", label: "Complete order", icon: CheckCircle2, onSelect: () => void complete() }] : []),
    ...(canAccess ? [
      { key: "grant", label: "Grant access", icon: Gift, onSelect: () => grant.open(true) },
      { key: "revoke", label: "Revoke access", icon: ShieldOff, onSelect: () => revoke.open(true), danger: true },
    ] : []),
    ...(canCancel ? [{ key: "cancel", label: "Cancel order", icon: XCircle, onSelect: () => cancel.open(true), danger: true }] : []),
  ];
  const stop = (e: React.SyntheticEvent) => e.stopPropagation();  // rows open the order on click

  return (
    <span className="contents" onClick={stop} onKeyDown={stop}>
      {layout === "menu" ? (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button type="button" size="sm" variant="ghost" aria-label={`Actions for order ${order.order_reference}`}
              loading={busy === "complete"} className="size-8 p-0 text-slate-600 hover:text-navy-950">
              <MoreVertical />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="min-w-48">
            {items.map((it, i) => (
              <React.Fragment key={it.key}>
                {it.danger && i > 0 && !items[i - 1]?.danger ? <DropdownMenuSeparator /> : null}
                <DropdownMenuItem onSelect={it.onSelect}
                  className={it.danger ? "text-red-700 data-[highlighted]:bg-red-50 data-[highlighted]:text-red-800 [&_svg]:!text-red-600" : undefined}>
                  <it.icon /> {it.label}
                </DropdownMenuItem>
              </React.Fragment>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      ) : (
        <div className="flex flex-wrap gap-2">
          {items.map((it) => (
            <Button key={it.key} type="button" size="sm" variant={it.key === "complete" ? "primary" : "outline"}
              loading={busy === it.key} onClick={it.onSelect}
              className={it.danger ? "text-red-700 hover:bg-red-50 hover:text-red-800" : undefined}>
              <it.icon /> {it.label}
            </Button>
          ))}
        </div>
      )}

      <FormDialog
        {...offline.props}
        title="Record an offline payment?"
        description={`Paystack has no successful payment for order ${order.order_reference}. If the customer paid another way (bank transfer, WhatsApp order), record it here: the order becomes paid, a receipt is issued and the downloads unlock.`}
        warning="Only record money you have actually received. This is logged in the audit trail under your name."
        fields={[{ name: "note", label: "Payment note", type: "textarea", required: true, minLength: 5, maxLength: 300,
          hint: "e.g. GTBank transfer, 12 Dec, ref 4471" }]}
        submitLabel={`Mark paid (${money(order.total_kobo)})`}
        onSubmit={async (v) => {
          const r = await exec("offline", () => api.completeOrder(order.id, { manual: true, note: String(v.note) }),
            "Offline payment recorded. The order is paid and the customer has access.");
          if (r) onChanged();
          return !!r;
        }}
      />
      <FormDialog
        {...grant.props}
        title="Grant access to this order's materials?"
        description="The materials are added to the customer's library at no charge, so they can download them now. The order is not marked paid and no receipt is issued."
        fields={[{ name: "note", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 300, hint: "e.g. goodwill after a failed card payment" }]}
        submitLabel="Grant access"
        onSubmit={async (v) => {
          const r = await exec("grant", () => api.grantOrderAccess(order.id, String(v.note)), "Access granted. The materials are in the customer's library.");
          if (r) onChanged();
          return !!r;
        }}
      />
      <FormDialog
        {...revoke.props}
        title="Revoke access to this order's materials?"
        description="The materials are removed from the customer's library and their download links stop working immediately. You can grant access again later."
        fields={[{ name: "note", label: "Reason", type: "textarea", required: true, minLength: 3, maxLength: 300 }]}
        submitLabel="Revoke access"
        tone="destructive"
        onSubmit={async (v) => {
          const r = await exec("revoke", () => api.revokeOrderAccess(order.id, String(v.note)));
          if (r) toast.success(r.revoked ? `Access revoked for ${r.revoked} material${r.revoked === 1 ? "" : "s"}.` : "This order had no active access to revoke.");
          if (r) onChanged();
          return !!r;
        }}
      />
      <FormDialog
        {...cancel.props}
        title="Cancel this unpaid order?"
        description="The customer can start a new checkout. Paid orders can't be cancelled; use a refund instead."
        fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 5, maxLength: 500 }]}
        submitLabel="Cancel order"
        tone="destructive"
        onSubmit={async (v) => {
          const r = await exec("cancel", () => api.cancelOrder(order.id, String(v.reason)), "Order cancelled.");
          if (r) onChanged();
          return !!r;
        }}
      />
    </span>
  );
}

function OrderDetail({ id, onChanged }: { id: string; onChanged: () => void }) {
  const detail = useLoad(() => api.getOrderDetail(id), [id]);
  const d = detail.data as (Record<string, unknown> & { order?: Order; customer?: { email: string; full_name: string | null } | null; payments?: Payment[]; refunds?: Refund[]; receipts?: Receipt[] }) | null;
  const order = d?.order ?? (d as unknown as Order | null);
  if (detail.loading) return <p className="p-5 text-sm text-slate-600">Loading…</p>;
  if (!order) return <p className="p-5 text-sm text-red-700">Couldn't load this order.</p>;
  return (
    <>
      <DrawerSection title="Summary" actions={<StatusPill status={order.status} />}>
        <KeyValues items={[
          ["Customer", d?.customer ? `${d.customer.full_name ?? ""} ${d.customer.email}` : "—"],
          ["Created", formatDateTime(order.created_at)],
          ["Subtotal", money(order.subtotal_kobo)],
          ["Discount", order.discount_kobo ? `${money(order.discount_kobo)} (${order.discount_code_snapshot ?? "code"})` : "—"],
          ["Total", money(order.total_kobo)],
          ["Paid", order.paid_at ? formatDateTime(order.paid_at) : "—"],
        ]} />
      </DrawerSection>
      <DrawerSection title="Items">
        <ul className="divide-y divide-border text-sm">
          {order.subscription ? <li className="flex justify-between gap-3 py-2"><span>{order.subscription.plan_name_snapshot} ({order.subscription.duration_days} days of practice)</span><span className="tabular-nums">{money(order.subscription.price_kobo)}</span></li> : null}
          {order.items?.map((i) => <li key={i.id} className="flex justify-between gap-3 py-2"><span>{i.product_title_snapshot}</span><span className="tabular-nums">{money(i.unit_price_kobo)}</span></li>)}
        </ul>
      </DrawerSection>
      {d?.payments?.length ? (
        <DrawerSection title="Payments">
          <ul className="space-y-2 text-sm">{d.payments.map((p) => <li key={p.id} className="flex items-center justify-between gap-3"><Mono>{p.short_ref}</Mono><StatusPill status={p.status} /></li>)}</ul>
        </DrawerSection>
      ) : null}
      <DrawerSection title="Actions">
        <OrderActions order={order} layout="buttons" onChanged={() => { detail.reload(); onChanged(); }} />
      </DrawerSection>
    </>
  );
}

// ================================================================================================ payments
export function PaymentsSection() {
  const list = useList((q) => api.listPayments(q), { status: "", reference: "" });
  const [selected, setSelected] = React.useState<Payment | null>(null);
  return (
    <>
      <AdminHeader title="Payments" description="Paystack transactions. Status changes only after the server verifies with Paystack." />
      <Toolbar>
        <SearchBox label="Search by payment reference" placeholder="Payment ID (8 digits)" value={list.filters.reference} onChange={(v) => list.setFilter("reference", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["INITIATED", "PENDING", "UNKNOWN", "SUCCEEDED", "FAILED", "ABANDONED", "CANCELLED", "REFUNDED"]} />
      </Toolbar>
      <DataTable
        caption="Payments"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={setSelected}
        columns={[
          { header: "Payment ID", cell: (p) => <Mono>{p.short_ref}</Mono> },
          { header: "Attempts", align: "right", cell: (p) => <span className="tabular-nums">{p.attempt_number}</span> },
          { header: "Paid", cell: (p) => (p.paid_at ? formatDateTime(p.paid_at) : "—") },
          { header: "Status", cell: (p) => <StatusPill status={p.status} /> },
          { header: "Refunded (₦)", align: "right", cell: (p) => <span className="tabular-nums">{p.refunded_kobo ? formatAmount(p.refunded_kobo) : "—"}</span> },
          { header: "Amount (₦)", align: "right", cell: (p) => <span className="font-semibold tabular-nums">{formatAmount(p.amount_kobo)}</span> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected ? `Payment ${selected.short_ref}` : ""}>
        {selected ? <PaymentDetailView id={selected.id} onChanged={list.reload} /> : null}
      </Drawer>
    </>
  );
}

function PaymentDetailView({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { can, user } = useSession();
  const owner = !!user?.roles.includes("super_admin");
  const detail = useLoad(() => api.getPaymentDetail(id), [id]);
  const { exec, busy } = useAction();
  const refund = useDialog();
  if (detail.loading) return <p className="p-5 text-sm text-slate-600">Loading…</p>;
  const d = detail.data;
  if (!d) return <p className="p-5 text-sm text-red-700">Couldn't load this payment.</p>;
  const p = d.payment;
  const refundable = p.status === "SUCCEEDED" && p.amount_kobo - p.refunded_kobo > 0;
  return (
    <>
      <DrawerSection title="Payment" actions={<StatusPill status={p.status} />}>
        <KeyValues items={[
          ["Amount", money(p.amount_kobo)], ["Refunded", money(p.refunded_kobo)], ["Attempts", String(p.attempt_number)], ["Paystack reference", <Mono key="ref">{p.reference}</Mono>],
          ["Paid", p.paid_at ? formatDateTime(p.paid_at) : "—"], ["Verified", p.verified_at ? formatDateTime(p.verified_at) : "—"], ["Failure", p.failure_reason ?? "—"],
        ]} />
        <div className="mt-4 flex flex-wrap gap-2">
          {can("payments.reconcile") ? (
            <Button size="sm" variant="outline" loading={busy === "verify"} onClick={async () => {
              const r = await exec("verify", () => api.verifyPayment(p.id));
              if (r) { detail.reload(); onChanged(); }
              if (r) toast.success(`Paystack verification: ${r.outcome.replace(/_/g, " ").toLowerCase()}.`);
            }}><BadgeCheck /> Re-verify with Paystack</Button>
          ) : null}
          {can("refunds.create") && refundable ? <Button size="sm" variant="outline" onClick={() => refund.open(true)}><RotateCcw /> Request refund</Button> : null}
        </div>
      </DrawerSection>
      <FormDialog
        {...refund.props}
        title="Request a refund"
        description={`Up to ${money(p.amount_kobo - p.refunded_kobo)} can be refunded. ${owner ? "Then approve it under Refunds." : "A different finance officer must approve it."}`}
        warning={<SecurityNote>Requires a fresh two-step code. The amount is checked and executed by the server through Paystack.</SecurityNote>}
        fields={[
          { name: "amount", label: "Amount in naira", type: "money", hint: "Leave empty to refund the full remaining amount." },
          { name: "reason", label: "Reason", type: "textarea", required: true, minLength: 5, maxLength: 500 },
          { name: "revoke_access", label: "Revoke the customer's access to the materials", type: "checkbox", defaultValue: true },
        ]}
        submitLabel="Submit for approval"
        onSubmit={async (v) => {
          const amount = v.amount ? nairaToKobo(String(v.amount)) : null;
          const r = await exec("refund", () =>
            withKey(`refund:${p.id}:${amount ?? "full"}`, (key) => api.requestRefund(p.id, { amount_kobo: amount, reason: String(v.reason), revoke_access: !!v.revoke_access }, key)),
            "Refund requested — awaiting approval.");
          if (r) detail.reload();
          return !!r;
        }}
      />
      {d.refunds.length ? (
        <DrawerSection title="Refunds">
          <ul className="space-y-2 text-sm">{d.refunds.map((r) => <li key={r.id} className="flex items-center justify-between gap-3"><span>{money(r.amount_kobo)} · {r.reason}</span><StatusPill status={r.status} /></li>)}</ul>
        </DrawerSection>
      ) : null}
      {d.reconciliation_cases.length ? (
        <DrawerSection title="Reconciliation cases">
          <ul className="space-y-2 text-sm">{d.reconciliation_cases.map((c) => <li key={c.id} className="flex items-center justify-between gap-3"><span>{c.kind.replace(/_/g, " ").toLowerCase()}</span><StatusPill status={c.status} /></li>)}</ul>
        </DrawerSection>
      ) : null}
      <DrawerSection title={`Webhook events (${d.webhook_events.length})`}>
        {d.webhook_events.length ? (
          <ul className="space-y-2 text-sm">{d.webhook_events.map((w) => <li key={w.id} className="flex items-center justify-between gap-3"><span>{w.event_type} · {formatDateTime(w.received_at)}</span><StatusPill status={w.status} /></li>)}</ul>
        ) : <p className="text-sm text-slate-600">No webhook received for this reference yet.</p>}
      </DrawerSection>
    </>
  );
}

// ================================================================================================ refunds
export function RefundsSection() {
  const { can, user } = useSession();
  const owner = !!user?.roles.includes("super_admin");
  const list = useList((q) => api.listRefunds(q), { status: "" });
  const [selected, setSelected] = React.useState<Refund | null>(null);
  const { exec, busy } = useAction();
  const decide = useDialog<{ refund: Refund; decision: "APPROVE" | "REJECT" }>();
  return (
    <>
      <AdminHeader title="Refunds" description={owner ? "Approve or reject requested refunds, including your own." : "Requested refunds need approval by a second finance officer (four-eyes) and a fresh two-step code."} />
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["PENDING_APPROVAL", "PROCESSING", "COMPLETED", "REJECTED", "FAILED"]} />
      </Toolbar>
      <DataTable
        caption="Refunds"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (r) => setSelected(await api.getRefund(r.id).catch(() => r))}
        columns={[
          { header: "Reference", cell: (r) => <Mono>{r.reference}</Mono> },
          { header: "Reason", cell: (r) => <span className="line-clamp-1 max-w-xs">{r.reason}</span> },
          { header: "Requested", cell: (r) => formatDateTime(r.created_at) },
          { header: "Status", cell: (r) => <StatusPill status={r.status} /> },
          { header: "Amount (₦)", align: "right", cell: (r) => <span className="font-semibold tabular-nums">{formatAmount(r.amount_kobo)}</span> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected ? `Refund ${selected.reference}` : ""}>
        {selected ? (
          <>
            <DrawerSection title="Refund" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[
                ["Amount", money(selected.amount_kobo)], ["Revoke access", selected.revoke_access ? "Yes" : "No"], ["Requested by", shortId(selected.requested_by)],
                ["Approved by", shortId(selected.approved_by)], ["Requested", formatDateTime(selected.created_at)], ["Completed", selected.completed_at ? formatDateTime(selected.completed_at) : "—"],
                ["Reason", selected.reason], ["Decision note", selected.decision_note ?? "—"], ["Failure", selected.failure_reason ?? "—"],
              ]} />
            </DrawerSection>
            <DrawerSection title="Actions">
              <div className="flex flex-wrap gap-2">
                {selected.status === "PENDING_APPROVAL" && can("refunds.approve") ? (
                  <>
                    <Button size="sm" onClick={() => decide.open({ refund: selected, decision: "APPROVE" })}>Approve & refund</Button>
                    <Button size="sm" variant="destructive" onClick={() => decide.open({ refund: selected, decision: "REJECT" })}>Reject</Button>
                  </>
                ) : null}
                {can("payments.reconcile") ? (
                  <Button size="sm" variant="outline" loading={busy === "sync"} onClick={async () => {
                    const r = await exec("sync", () => api.syncRefund(selected.id), "Refund status synced with Paystack.");
                    if (r) { setSelected(r.refund); list.reload(); }
                  }}><RefreshCw /> Sync with Paystack</Button>
                ) : null}
              </div>
            </DrawerSection>
          </>
        ) : null}
      </Drawer>
      <FormDialog
        {...decide.props}
        title={decide.target?.decision === "APPROVE" ? `Approve refund of ${money(decide.target.refund.amount_kobo)}?` : "Reject this refund?"}
        description={decide.target?.decision === "APPROVE" ? "Paystack will return the money to the customer's original payment method." : "The requester will see your note."}
        warning={owner ? <SecurityNote>Your decision is recorded in the audit log. An approved refund cannot be undone.</SecurityNote> : <SecurityNote>You'll be asked for a fresh two-step code. You can't approve a refund you requested yourself.</SecurityNote>}
        fields={[{ name: "note", label: "Decision note", type: "textarea", required: decide.target?.decision === "REJECT", minLength: 3, maxLength: 500 }]}
        submitLabel={decide.target?.decision === "APPROVE" ? "Approve refund" : "Reject refund"}
        tone={decide.target?.decision === "APPROVE" ? "primary" : "destructive"}
        onSubmit={async (v) => {
          const t = decide.target!;
          const r = await exec("decide", () => withKey(`refund-decision:${t.refund.id}`, (key) => api.decideRefund(t.refund.id, t.decision, String(v.note) || null, key)),
            t.decision === "APPROVE" ? "Refund approved." : "Refund rejected.");
          if (r) { setSelected(null); list.reload(); }
          return !!r;
        }}
      />
    </>
  );
}

// ================================================================================================ reconciliation
export function ReconciliationSection() {
  const list = useList((q) => api.listCases(q), { status: "OPEN" });
  const [selected, setSelected] = React.useState<ReconciliationCase | null>(null);
  const { exec, busy } = useAction();
  const resolve = useDialog<ReconciliationCase>();
  return (
    <>
      <AdminHeader
        title="Reconciliation"
        description="Differences between Paystack and our records. Resolving a case requires a fresh two-step code."
        actions={<Button variant="outline" loading={busy === "run"} onClick={async () => {
          const r = await exec("run", () => api.runReconciliation(), "Reconciliation run finished.");
          if (r) list.reload();
        }}><Scale /> Run reconciliation now</Button>}
      />
      <Toolbar>
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["OPEN", "RESOLVED"]} />
      </Toolbar>
      <DataTable
        caption="Reconciliation cases"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (c) => setSelected(await api.getCase(c.id).catch(() => c))}
        empty="No cases. Paystack and our records agree."
        columns={[
          { header: "Kind", cell: (c) => c.kind.replace(/_/g, " ").toLowerCase().replace(/^\w/, (x) => x.toUpperCase()) },
          { header: "Provider ref.", cell: (c) => <Mono>{c.provider_reference ?? "—"}</Mono> },
          { header: "Opened", cell: (c) => formatDateTime(c.created_at) },
          { header: "Status", cell: (c) => <StatusPill status={c.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title="Reconciliation case">
        {selected ? (
          <>
            <DrawerSection title="Case" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[["Kind", selected.kind], ["Payment", shortId(selected.payment_id)], ["Order", shortId(selected.order_id)], ["Provider ref.", selected.provider_reference], ["Resolution", selected.resolution ?? "—"], ["Action", selected.resolution_action ?? "—"]]} />
            </DrawerSection>
            <DrawerSection title="Details"><JsonBlock value={selected.details} /></DrawerSection>
            {selected.status === "OPEN" ? (
              <DrawerSection title="Actions"><Button size="sm" onClick={() => resolve.open(selected)}>Resolve case</Button></DrawerSection>
            ) : null}
          </>
        ) : null}
      </Drawer>
      <FormDialog
        {...resolve.props}
        title="Resolve case"
        warning={<SecurityNote>Requires a fresh two-step code. "Refund payment" sends money back through Paystack.</SecurityNote>}
        fields={[
          { name: "action", label: "Action", type: "select", required: true, options: [
            { value: "RECHECK", label: "Re-check with Paystack" }, { value: "MARK_RESOLVED", label: "Mark resolved (no money movement)" }, { value: "REFUND_PAYMENT", label: "Refund the payment" },
          ] },
          { name: "note", label: "Note", type: "textarea", required: true, minLength: 5, maxLength: 1000 },
        ]}
        submitLabel="Resolve"
        onSubmit={async (v) => {
          const c = resolve.target!;
          const action = String(v.action) as "MARK_RESOLVED" | "REFUND_PAYMENT" | "RECHECK";
          const r = await exec("resolve", () => withKey(`resolve:${c.id}:${action}`, (key) => api.resolveCase(c.id, action, String(v.note), key)), "Case updated.");
          if (r) { setSelected(null); list.reload(); }
          return !!r;
        }}
      />
    </>
  );
}

// ================================================================================================ webhooks
export function WebhooksSection() {
  const list = useList((q) => api.listWebhooks(q), { status: "", reference: "" });
  const [selected, setSelected] = React.useState<WebhookEvent | null>(null);
  const { exec, busy } = useAction();
  return (
    <>
      <AdminHeader title="Webhook events" description="Signed Paystack notifications as received (signature verified, stored verbatim, de-duplicated by payload hash)." />
      <Toolbar>
        <SearchBox label="Search by reference" placeholder="Payment reference" value={list.filters.reference} onChange={(v) => list.setFilter("reference", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["RECEIVED", "PROCESSED", "IGNORED"]} />
      </Toolbar>
      <DataTable
        caption="Webhook events"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={async (w) => setSelected(await api.getWebhook(w.id).catch(() => w))}
        columns={[
          { header: "Event", cell: (w) => w.event_type },
          { header: "Reference", cell: (w) => <Mono>{w.reference ?? "—"}</Mono> },
          { header: "Received", cell: (w) => formatDateTime(w.received_at) },
          { header: "Status", cell: (w) => <StatusPill status={w.status} /> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
      <Drawer open={!!selected} onClose={() => setSelected(null)} title={selected ? selected.event_type : ""}>
        {selected ? (
          <>
            <DrawerSection title="Event" actions={<StatusPill status={selected.status} />}>
              <KeyValues items={[["Provider", selected.provider], ["Reference", selected.reference], ["Received", formatDateTime(selected.received_at)], ["Processed", selected.processed_at ? formatDateTime(selected.processed_at) : "—"], ["Note", selected.note ?? "—"], ["Payload hash", <Mono key="h">{selected.payload_hash.slice(0, 24)}…</Mono>]]} />
              <Button className="mt-4" size="sm" variant="outline" loading={busy === "re"} onClick={async () => {
                const r = await exec("re", () => api.reprocessWebhook(selected.id), "Event reprocessed.");
                if (r) { setSelected(r); list.reload(); }
              }}><RefreshCw /> Reprocess</Button>
            </DrawerSection>
            <DrawerSection title="Payload"><JsonBlock value={selected.payload} /></DrawerSection>
          </>
        ) : null}
      </Drawer>
    </>
  );
}

// ================================================================================================ discounts
export function DiscountsSection() {
  const list = useLoad(api.listDiscounts, []);
  const categories = useLoad(() => api.adminCategories().catch(() => []), []);
  const { exec, busy } = useAction();
  const create = useDialog();
  const editDialog = useDialog<Discount>();
  const editing = editDialog.target;
  const [rows, setRows] = React.useState<Discount[] | null>(null);
  React.useEffect(() => setRows(list.data), [list.data]);
  return (
    <>
      <AdminHeader title="Discount codes" description="Codes are validated and applied by the server at checkout." actions={<Button onClick={() => create.open(true)}><Plus /> New code</Button>} />
      <DataTable
        caption="Discount codes"
        rows={rows}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        onRowClick={(d) => editDialog.open(d)}
        columns={[
          { header: "Code", cell: (d) => <Mono className="text-sm font-semibold">{d.code}</Mono> },
          { header: "Value (₦ or %)", cell: (d) => (d.kind === "PERCENT" ? `${d.value}%${d.max_discount_kobo ? ` (max ${formatAmount(d.max_discount_kobo)})` : ""}` : formatAmount(d.value)) },
          { header: "Min. spend (₦)", align: "right", cell: (d) => <span className="tabular-nums">{d.min_subtotal_kobo ? formatAmount(d.min_subtotal_kobo) : "—"}</span> },
          { header: "Used", cell: (d) => `${d.redemptions_count}${d.max_redemptions ? ` / ${d.max_redemptions}` : ""}` },
          { header: "Ends", cell: (d) => (d.ends_at ? formatDate(d.ends_at) : "No end") },
          { header: "Status", cell: (d) => <StatusPill status={d.status} /> },
          { header: "", align: "right", cell: (d) => (
            <span className="inline-flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
              <Button size="sm" variant="ghost" loading={busy === d.id} onClick={async () => {
                const r = await exec(d.id, () => api.updateDiscount(d.id, { status: d.status === "ACTIVE" ? "DISABLED" : "ACTIVE" }), d.status === "ACTIVE" ? "Code disabled." : "Code enabled.");
                if (r) setRows((rs) => rs?.map((x) => (x.id === r.id ? r : x)) ?? null);
              }}>{d.status === "ACTIVE" ? "Disable" : "Enable"}</Button>
              <Button size="sm" variant="ghost" aria-label={`Edit ${d.code}`} onClick={() => editDialog.open(d)}><Pencil /></Button>
              <DeleteButton
                what="discount code" name={d.code}
                onDelete={() => api.deleteDiscount(d.id)} onDone={() => setRows((rs) => rs?.filter((x) => x.id !== d.id) ?? null)}
                note={d.redemptions_count ? "This code has been used, so it is kept for order records. Disable it instead." : undefined}
              />
            </span>
          ) },
        ]}
      />
      <FormDialog
        {...create.props}
        title="New discount code"
        fields={[
          { name: "code", label: "Code", required: true, minLength: 3, maxLength: 40, hint: "Letters, numbers, - and _ only." },
          { name: "description", label: "Description", maxLength: 300 },
          { name: "kind", label: "Type", type: "select", required: true, options: [{ value: "PERCENT", label: "Percentage" }, { value: "FIXED", label: "Fixed amount" }] },
          { name: "value", label: "Value", required: true, hint: "Percent (e.g. 10) or naira amount for fixed codes." },
          { name: "min", label: "Minimum spend (naira)", type: "money" },
          { name: "max", label: "Maximum discount (naira)", type: "money" },
          { name: "max_redemptions", label: "Total uses allowed", type: "number" },
          { name: "category_id", label: "Only for category", type: "select", options: (categories.data ?? []).map((c) => ({ value: c.id, label: c.name })) },
          { name: "ends_at", label: "Ends", type: "date" },
        ]}
        submitLabel="Create code"
        onSubmit={async (v) => {
          if (!/^[A-Za-z0-9_-]{3,40}$/.test(String(v.code))) return toast.error("Use 3–40 letters, numbers, - or _."), false;
          const kind = String(v.kind) as "PERCENT" | "FIXED";
          const value = kind === "PERCENT" ? Math.round(Number(v.value)) : nairaToKobo(String(v.value));
          if (!Number.isFinite(value) || value <= 0 || (kind === "PERCENT" && value > 100)) return toast.error("Enter a valid value."), false;
          const r = await exec("create", () => api.createDiscount({
            code: String(v.code).toUpperCase(), description: String(v.description) || null, kind, value,
            min_subtotal_kobo: v.min ? nairaToKobo(String(v.min)) : 0, max_discount_kobo: v.max ? nairaToKobo(String(v.max)) : null,
            max_redemptions: v.max_redemptions ? Number(v.max_redemptions) : null, category_id: String(v.category_id) || null,
            ends_at: v.ends_at ? new Date(`${v.ends_at}T23:59:59+01:00`).toISOString() : null, // end of that day, Nigeria time
          }), "Discount code created.");
          if (r) setRows((rs) => [r, ...(rs ?? [])]);
          return !!r;
        }}
      />
      <FormDialog
        {...editDialog.props}
        title={editing ? `Edit ${editing.code}` : "Edit code"}
        description="The code, type and value can't change once created (orders already rely on them). Create a new code for different terms."
        fields={[
          { name: "description", label: "Description", maxLength: 300, defaultValue: editing?.description ?? "" },
          { name: "max_redemptions", label: "Total uses allowed", type: "number", hint: "Leave empty for unlimited.", defaultValue: editing?.max_redemptions ?? undefined },
          { name: "ends_at", label: "Ends (Nigeria time, end of day)", type: "date", hint: "Leave empty for no end date.", defaultValue: toNigeriaInput(editing?.ends_at)?.slice(0, 10) },
        ]}
        submitLabel="Save changes"
        onSubmit={async (v) => {
          if (!editing) return false;
          const uses = v.max_redemptions ? Number(v.max_redemptions) : null;
          if (uses !== null && (!Number.isInteger(uses) || uses < Math.max(1, editing.redemptions_count))) {
            return toast.error(`Total uses must be a whole number of at least ${Math.max(1, editing.redemptions_count)}.`), false;
          }
          const r = await exec("edit", () => api.updateDiscount(editing.id, {
            description: String(v.description) || null, max_redemptions: uses,
            ends_at: v.ends_at ? new Date(`${v.ends_at}T23:59:59+01:00`).toISOString() : null,
          }), "Discount code saved.");
          if (r) setRows((rs) => rs?.map((x) => (x.id === r.id ? r : x)) ?? null);
          return !!r;
        }}
      />
    </>
  );
}

// ================================================================================================ receipts
export function ReceiptsSection() {
  const { can } = useSession();
  const list = useList((q) => api.listReceipts(q), { generation_status: "", receipt_number: "" });
  const { exec, busy } = useAction();
  return (
    <>
      <AdminHeader title="Receipts" description="Receipts are issued automatically for every confirmed payment." />
      <Toolbar>
        <SearchBox label="Search by receipt number" placeholder="Receipt ID (8 digits)" value={list.filters.receipt_number} onChange={(v) => list.setFilter("receipt_number", v)} />
        <FilterSelect label="PDF status" value={list.filters.generation_status} onChange={(v) => list.setFilter("generation_status", v)} options={["PENDING", "GENERATED", "FAILED"]} />
      </Toolbar>
      {list.data?.items.some((r) => r.generation_status === "FAILED") ? <Alert tone="warning" className="mb-4">Some receipt PDFs failed to generate. Regenerate them so customers can download a copy.</Alert> : null}
      <DataTable
        caption="Receipts"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        columns={[
          { header: "Receipt ID", cell: (r) => <Mono>{r.short_number}</Mono> },
          { header: "Issued", cell: (r) => formatDateTime(r.issued_at) },
          { header: "PDF", cell: (r) => <StatusPill status={r.generation_status} /> },
          { header: "Amount (₦)", align: "right", cell: (r) => <span className="font-semibold tabular-nums">{formatAmount(r.amount_kobo)}</span> },
          { header: "", align: "right", cell: (r) => can("receipts.manage") && r.generation_status !== "GENERATED" ? (
            <Button size="sm" variant="ghost" loading={busy === r.id} onClick={async () => { if (await exec(r.id, () => api.regenerateReceipt(r.id), "Receipt regeneration queued.")) list.reload(); }}><RefreshCw /> Regenerate</Button>
          ) : null },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}
