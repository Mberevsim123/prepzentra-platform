"use client";

import { ArrowRight, Download, FileText, GraduationCap, LibraryBig, ReceiptText, ShoppingBag } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { EmptyState, ErrorState, OrderStatusBadge, PaymentStatusBadge, Price } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Skeleton } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { cancelOrder, getOrder, getReceipt, issueDownload, myPayments, myEntitlements, redeemDownload, myOrders, myReceipts, receiptDownloadUrl } from "@/features/commerce/api";
import { usePayOrder } from "@/features/commerce/use-pay-order";
import { ApiError } from "@/lib/api/client";
import type { Entitlement, Order, Receipt } from "@/lib/api/types";
import { idempotencyKeyFor, settleIdempotencyKey } from "@/lib/idempotency";
import { formatAmount, formatDate, formatDateTime, formatNaira } from "@/lib/utils";
import { useAsync } from "../use-async";

// ------------------------------------------------------------------------------------------------ shared bits
function Heading({ title, description, action }: { title: string; description?: string; action?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-bold text-navy-950">{title}</h1>
        {description ? <p className="mt-1 text-sm text-slate-600">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}

function ListSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-20 w-full" />
      ))}
    </div>
  );
}

function LoadError({ retry }: { retry: () => void }) {
  return (
    <ErrorState
      title="We couldn't load this page"
      description="Check your connection and try again. Your purchases are safe."
      action={
        <Button variant="outline" onClick={retry}>
          Try again
        </Button>
      }
    />
  );
}

// ------------------------------------------------------------------------------------------------ overview
export function AccountOverview() {
  const { user } = useSession();
  const orders = useAsync(myOrders);
  const library = useAsync(myEntitlements);
  const receipts = useAsync(myReceipts);
  const pending = orders.data?.filter((o) => o.status === "PENDING_PAYMENT") ?? [];

  const stats = [
    { label: "Materials", value: library.data?.length, href: "/account/library", icon: LibraryBig },
    { label: "Orders", value: orders.data?.length, href: "/account/orders", icon: ShoppingBag },
    { label: "Receipts", value: receipts.data?.length, href: "/account/receipts", icon: ReceiptText },
  ];

  return (
    <>
      <Heading title={`Welcome${user?.full_name ? `, ${user.full_name.split(" ")[0]}` : ""}`} description={user?.email} />
      {pending.length ? (
        <Alert tone="warning" className="mb-6" title={`${pending.length} order${pending.length > 1 ? "s" : ""} awaiting payment`}>
          <Link href={`/account/orders/${pending[0]!.id}`} className="font-medium underline underline-offset-4">
            Review and complete payment
          </Link>
        </Alert>
      ) : null}
      <ul className="grid auto-rows-fr gap-4 sm:grid-cols-3">
        {stats.map(({ label, value, href, icon: Icon }) => (
          <li key={label}>
            <Link href={href} className="group block h-full rounded-lg border border-border bg-white p-5 shadow-card transition-colors hover:border-sun-400">
              <Icon className="size-5 text-emerald-700" aria-hidden />
              <p className="mt-3 text-sm text-slate-600">{label}</p>
              <p className="text-2xl font-bold tabular-nums text-navy-950">{value ?? <Skeleton className="mt-1 h-7 w-10" />}</p>
            </Link>
          </li>
        ))}
      </ul>

      <Link href="/account/practice" className="mt-4 flex items-center gap-4 rounded-lg border border-border bg-white p-5 shadow-card transition-colors hover:border-sun-400">
        <GraduationCap className="size-6 shrink-0 text-emerald-700" aria-hidden />
        <span className="flex-1">
          <span className="block font-semibold text-navy-950">My practice</span>
          <span className="block text-sm text-slate-600">JAMB, WAEC and NECO subscription, sessions and scores</span>
        </span>
        <ArrowRight className="size-5 text-slate-500" aria-hidden />
      </Link>

      <section aria-labelledby="recent-materials" className="mt-10">
        <div className="mb-4 flex items-center justify-between">
          <h2 id="recent-materials" className="text-lg font-semibold text-navy-950">
            Recent materials
          </h2>
          <Link href="/account/library" className="text-sm font-medium text-emerald-800 hover:underline underline-offset-4">
            View all
          </Link>
        </div>
        {library.loading ? (
          <ListSkeleton rows={2} />
        ) : library.error ? (
          <LoadError retry={library.retry} />
        ) : library.data?.length ? (
          <ul className="space-y-3">
            {library.data.slice(0, 3).map((e) => (
              <EntitlementRow key={e.id} entitlement={e} />
            ))}
          </ul>
        ) : (
          <EmptyState
            icon={LibraryBig}
            title="No materials yet"
            description="Materials you buy appear here, ready to download."
            action={
              <Button asChild>
                <Link href="/materials">Browse materials</Link>
              </Button>
            }
          />
        )}
      </section>
    </>
  );
}

// ------------------------------------------------------------------------------------------------ library
export function LibraryView() {
  const library = useAsync(myEntitlements);
  return (
    <>
      <Heading title="My materials" description="Download your purchased packs. Each download is a personalised, watermarked PDF." />
      {library.loading ? (
        <ListSkeleton />
      ) : library.error ? (
        <LoadError retry={library.retry} />
      ) : library.data?.length ? (
        <ul className="space-y-3">
          {library.data.map((e) => (
            <EntitlementRow key={e.id} entitlement={e} />
          ))}
        </ul>
      ) : (
        <EmptyState
          icon={LibraryBig}
          title="Your library is empty"
          description="When you buy a pack it appears here straight after payment is confirmed."
          action={
            <Button asChild>
              <Link href="/materials">Browse materials</Link>
            </Button>
          }
        />
      )}
    </>
  );
}

function EntitlementRow({ entitlement }: { entitlement: Entitlement }) {
  const [item, setItem] = React.useState(entitlement);
  const [busy, setBusy] = React.useState(false);

  async function download() {
    setBusy(true);
    try {
      const grant = await issueDownload(item.id);
      setItem((e) => ({ ...e, downloads_used: e.downloads_used + 1, downloads_remaining: Math.max(0, e.downloads_remaining - 1) }));
      await redeemDownload(grant, `${item.slug}.pdf`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "We couldn't prepare your download. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const exhausted = item.downloads_remaining <= 0;
  return (
    <li>
      <Card className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-md bg-emerald-50 text-emerald-800">
          <FileText className="size-6" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <Link href={`/materials/${item.slug}`} className="font-medium text-navy-950 hover:underline underline-offset-4">
            {item.title}
          </Link>
          <p className="mt-1 text-sm text-slate-600">
            Order {item.order_reference} · {formatDate(item.created_at)} ·{" "}
            <span className={exhausted ? "font-medium text-red-700" : undefined}>
              {item.downloads_remaining} of {item.download_limit} downloads left
            </span>
          </p>
        </div>
        {!item.ready ? (
          <Badge tone="warning">Preparing file</Badge>
        ) : exhausted ? (
          <Button asChild variant="outline" size="sm">
            <Link href="/contact?topic=download">Request more</Link>
          </Button>
        ) : (
          <Button size="sm" onClick={download} loading={busy}>
            <Download /> Download PDF
          </Button>
        )}
      </Card>
    </li>
  );
}

// ------------------------------------------------------------------------------------------------ orders
export function OrdersView() {
  const orders = useAsync(myOrders);
  return (
    <>
      <Heading title="Orders" description="Every checkout, including unpaid and expired ones." />
      {orders.loading ? (
        <ListSkeleton />
      ) : orders.error ? (
        <LoadError retry={orders.retry} />
      ) : orders.data?.length ? (
        <Card className="overflow-hidden">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Your orders</caption>
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600">
              <tr>
                <th scope="col" className="px-4 py-3 font-semibold">Order</th>
                <th scope="col" className="hidden px-4 py-3 font-semibold sm:table-cell">Date</th>
                <th scope="col" className="px-4 py-3 font-semibold">Status</th>
                <th scope="col" className="px-4 py-3 text-right font-semibold">Total (₦)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {orders.data.map((o) => (
                <tr key={o.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3.5">
                    <Link href={`/account/orders/${o.id}`} className="font-mono text-xs font-medium text-navy-950 underline-offset-4 hover:underline">
                      {o.order_reference}
                    </Link>
                    <p className="mt-0.5 text-xs text-slate-600">
                      {o.subscription ? `Practice: ${o.subscription.plan_name_snapshot}` : `${o.items.length} item${o.items.length === 1 ? "" : "s"}`}
                    </p>
                  </td>
                  <td className="hidden px-4 py-3.5 text-slate-700 sm:table-cell">{formatDate(o.created_at)}</td>
                  <td className="px-4 py-3.5">
                    <OrderStatusBadge status={o.status} />
                  </td>
                  <td className="px-4 py-3.5 text-right">
                    <span className="font-bold tabular-nums text-navy-950">{formatAmount(o.total_kobo)}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ) : (
        <EmptyState
          icon={ShoppingBag}
          title="No orders yet"
          description="Your orders and their payment status will appear here."
          action={
            <Button asChild>
              <Link href="/materials">Browse materials</Link>
            </Button>
          }
        />
      )}
    </>
  );
}

export function OrderDetailView({ orderId }: { orderId: string }) {
  const order = useAsync(() => getOrder(orderId), [orderId]);
  const attempts = useAsync(async () => (await myPayments()).filter((p) => p.order_id === orderId), [orderId]);
  const { pay, paying, error } = usePayOrder();

  if (order.loading) return <ListSkeleton rows={2} />;
  if (order.error) return <LoadError retry={order.retry} />;
  const o = order.data;
  if (!o)
    return (
      <EmptyState
        icon={ShoppingBag}
        title="Order not found"
        description="It may belong to another account."
        action={
          <Button asChild variant="outline">
            <Link href="/account/orders">Back to orders</Link>
          </Button>
        }
      />
    );

  const expired = new Date(o.expires_at).getTime() < Date.now();
  return (
    <>
      <Heading
        title={`Order ${o.order_reference}`}
        description={`Placed ${formatDateTime(o.created_at)}`}
        action={<OrderStatusBadge status={o.status} />}
      />
      {o.status === "PENDING_PAYMENT" && !expired ? (
        <Alert tone="warning" className="mb-6" title="Awaiting payment">
          <p>Complete payment before {formatDateTime(o.expires_at)} to keep these prices.</p>
          {error ? <p className="mt-2 font-medium text-red-800">{error.message}</p> : null}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" loading={paying} onClick={() => pay(o)}>
              Pay {formatNaira(o.total_kobo, { exact: true })}
            </Button>
            <CancelOrderButton orderId={o.id} onCancelled={order.setData} />
          </div>
        </Alert>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem] lg:items-start">
        <Card>
          <h2 className="border-b border-border px-5 py-4 text-base font-semibold text-navy-950">Items</h2>
          <ul className="divide-y divide-border">
            {o.subscription ? (
              <li className="flex items-center gap-3 px-5 py-4 text-sm">
                <GraduationCap className="size-5 shrink-0 text-navy-700" aria-hidden />
                <span className="flex-1 text-navy-950">
                  {o.subscription.plan_name_snapshot}
                  <span className="block text-slate-600">{o.subscription.duration_days} days of examination practice</span>
                </span>
                <Price kobo={o.subscription.price_kobo} />
              </li>
            ) : null}
            {o.items.map((i) => (
              <li key={i.id} className="flex items-center gap-3 px-5 py-4 text-sm">
                <FileText className="size-5 shrink-0 text-navy-700" aria-hidden />
                <Link href={`/materials/${i.product_slug_snapshot}`} className="flex-1 text-navy-950 hover:underline underline-offset-4">
                  {i.product_title_snapshot}
                </Link>
                <Price kobo={i.unit_price_kobo} />
              </li>
            ))}
          </ul>
        </Card>
        <Card className="p-5">
          <dl className="space-y-2 text-sm">
            <Row label="Subtotal" value={formatNaira(o.subtotal_kobo, { exact: true })} />
            {o.discount_kobo ? <Row label="Discount" value={`−${formatNaira(o.discount_kobo, { exact: true })}`} /> : null}
            <Row label="Total" value={formatNaira(o.total_kobo, { exact: true })} strong />
            {o.paid_at ? <Row label="Paid" value={formatDateTime(o.paid_at)} /> : null}
          </dl>
          {o.status === "PAID" ? (
            <div className="mt-5 grid gap-2">
              <Button asChild size="sm">
                {o.subscription ? <Link href="/account/practice">Go to my practice</Link> : <Link href="/account/library">Open my materials</Link>}
              </Button>
              <Button asChild size="sm" variant="outline">
                <Link href="/account/receipts">View receipt</Link>
              </Button>
            </div>
          ) : null}
          {attempts.data?.length ? (
            <div className="mt-5 border-t border-border pt-4">
              <h3 className="text-sm font-semibold text-navy-950">Payment attempts</h3>
              <ul className="mt-2 space-y-2">
                {attempts.data.map((p) => (
                  <li key={p.id} className="flex items-center justify-between gap-2 text-xs">
                    <span className="truncate font-mono text-slate-700">Payment {p.short_ref}</span>
                    <PaymentStatusBadge status={p.status} />
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <Link href={`/contact?topic=payment&order=${o.order_reference}`} className="mt-5 inline-flex items-center gap-1 text-sm font-medium text-emerald-800 hover:underline underline-offset-4">
            Problem with this order? <ArrowRight className="size-4" aria-hidden />
          </Link>
        </Card>
      </div>
    </>
  );
}

function Row({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-slate-600">{label}</dt>
      <dd className={strong ? "font-bold tabular-nums text-navy-950" : "tabular-nums text-navy-950"}>{value}</dd>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ receipts
export function ReceiptsView() {
  const receipts = useAsync(myReceipts);
  const [open, setOpen] = React.useState<Receipt | null>(null);
  async function toggle(r: Receipt) {
    if (open?.id === r.id) return setOpen(null);
    setOpen(r);
    try {
      setOpen(await getReceipt(r.id)); // latest generation status / snapshot
    } catch {
      /* keep the list copy */
    }
  }
  return (
    <>
      <Heading title="Receipts" description="Official receipts for every confirmed payment." />
      {receipts.loading ? (
        <ListSkeleton />
      ) : receipts.error ? (
        <LoadError retry={receipts.retry} />
      ) : receipts.data?.length ? (
        <ul className="space-y-3">
          {receipts.data.map((r) => (
            <li key={r.id}>
              <Card className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
                <ReceiptText className="size-6 shrink-0 text-navy-700" aria-hidden />
                <div className="flex-1">
                  <p className="font-mono text-sm font-medium text-navy-950">{r.short_number}</p>
                  <p className="text-sm text-slate-600">Issued {formatDateTime(r.issued_at)}</p>
                </div>
                <Price kobo={r.amount_kobo} />
                <div className="flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => toggle(r)} aria-expanded={open?.id === r.id}>
                    {open?.id === r.id ? "Hide" : "View"}
                  </Button>
                  {r.download_available && receiptDownloadUrl(r.id) ? (
                    <Button asChild size="sm">
                      <a href={receiptDownloadUrl(r.id)!}>
                        <Download /> PDF
                      </a>
                    </Button>
                  ) : r.generation_status === "PENDING" ? (
                    <Badge tone="warning">Generating</Badge>
                  ) : null}
                </div>
              </Card>
              {open?.id === r.id ? <ReceiptDocument receipt={r} /> : null}
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState icon={ReceiptText} title="No receipts yet" description="A receipt is issued automatically after each confirmed payment." />
      )}
    </>
  );
}

/** On-screen rendering of the receipt snapshot (the server's PDF is the authoritative copy). */
function ReceiptDocument({ receipt }: { receipt: Receipt }) {
  const snap = receipt.snapshot as { order_reference?: string; payment_reference?: string; items?: { title: string; amount_kobo: number }[] };
  return (
    <Card className="mt-2 p-6 print:shadow-none">
      <div className="flex items-start justify-between gap-4 border-b border-border pb-4">
        <div>
          <p className="text-lg font-bold text-navy-950">PrepZentra</p>
          <p className="text-xs text-slate-600">Payment receipt</p>
        </div>
        <div className="text-right text-sm">
          <p className="font-mono font-medium text-navy-950">{receipt.short_number}</p>
          <p className="text-slate-600">{formatDateTime(receipt.issued_at)}</p>
        </div>
      </div>
      <dl className="mt-4 grid gap-1 text-sm sm:grid-cols-2">
        <Row label="Order" value={receipt.order_ref ?? snap.order_reference ?? "—"} />
        <Row label="Payment ID" value={receipt.payment_short_ref ?? snap.payment_reference ?? "—"} />
      </dl>
      <table className="mt-4 w-full text-sm">
        <caption className="sr-only">Receipt items</caption>
        <thead>
          <tr className="border-b border-border text-left text-xs uppercase text-slate-600">
            <th scope="col" className="py-2 font-semibold">Item</th>
            <th scope="col" className="py-2 text-right font-semibold">Amount</th>
          </tr>
        </thead>
        <tbody>
          {(snap.items ?? []).map((i, idx) => (
            <tr key={idx} className="border-b border-border">
              <td className="py-2 text-navy-950">{i.title}</td>
              <td className="py-2 text-right tabular-nums">{formatNaira(i.amount_kobo, { exact: true })}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" className="pt-3 text-left font-semibold text-navy-950">Total paid</th>
            <td className="pt-3 text-right font-bold tabular-nums text-navy-950">{formatNaira(receipt.amount_kobo, { exact: true })}</td>
          </tr>
        </tfoot>
      </table>
      <div className="mt-4 flex items-center justify-between gap-3">
        <PaymentStatusBadge status="SUCCEEDED" />
        <Button variant="ghost" size="sm" onClick={() => window.print()}>
          Print
        </Button>
      </div>
    </Card>
  );
}

function CancelOrderButton({ orderId, onCancelled }: { orderId: string; onCancelled: (o: Order) => void }) {
  const [confirming, setConfirming] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  async function cancel() {
    const op = `cancel:${orderId}`;
    setBusy(true);
    try {
      onCancelled(await cancelOrder(orderId, idempotencyKeyFor(op)));
      settleIdempotencyKey(op);
      toast.success("Order cancelled.");
    } catch (e) {
      if (!(e instanceof ApiError && e.outcomeUnknown)) settleIdempotencyKey(op);
      toast.error(e instanceof ApiError ? e.message : "We couldn't cancel the order.");
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }
  if (!confirming)
    return <Button size="sm" variant="ghost" onClick={() => setConfirming(true)}>Cancel order</Button>;
  return (
    <span className="inline-flex items-center gap-2 text-sm">
      Cancel this order?
      <Button size="sm" variant="destructive" loading={busy} onClick={cancel}>Yes, cancel</Button>
      <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>No</Button>
    </span>
  );
}
