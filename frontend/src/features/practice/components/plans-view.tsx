"use client";

import { CalendarDays, CircleAlert, CircleCheck, Hourglass, Lock } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import * as React from "react";
import { EmptyState, ErrorState, Price } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/overlays";
import { Alert, Card, Skeleton } from "@/components/ui/primitives";
import { useAsync } from "@/features/account/use-async";
import { VerificationBanner } from "@/features/account/components/verification-banner";
import { useSession } from "@/features/auth/session-provider";
import { usePayOrder } from "@/features/commerce/use-pay-order";
import { ApiError } from "@/lib/api/client";
import { idempotencyKeyFor, settleIdempotencyKey } from "@/lib/idempotency";
import { cn, formatDateTime, formatNaira } from "@/lib/utils";
import { getCatalogue, listOffers, orderPlan, quotePlan } from "../api";
import type { CatalogueExam, SubscriptionOffer } from "../types";

/** Whole naira, rounded up so a plan never looks cheaper than it is. */
const perDay = (o: SubscriptionOffer) => `₦${Math.ceil(o.price_kobo / o.duration_days / 100).toLocaleString("en-NG")}`;
const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

/** `offers` and `catalogue` come with the page; "Show the current plans" and "Try again" read them afresh. */
export function PlansView({ exam, offers: first, catalogue: firstCatalogue }: { exam: string; offers: SubscriptionOffer[] | null; catalogue: CatalogueExam[] | null }) {
  const { user, status } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const [data, setData] = React.useState(first && firstCatalogue ? { offers: first, catalogue: firstCatalogue } : null);
  const [loading, setLoading] = React.useState(false);
  const [chosen, setChosen] = React.useState<SubscriptionOffer | null>(null);
  async function reload() {
    setLoading(true);
    try {
      const [offers, catalogue] = await Promise.all([listOffers(), getCatalogue()]);
      setData({ offers, catalogue });
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  }

  if (!data)
    return <ErrorState title="We couldn't load the plans" description="Check your connection and try again." action={<Button variant="outline" loading={loading} onClick={reload}>Try again</Button>} />;

  const { offers, catalogue } = data;
  const byId = new Map(catalogue.map((e) => [e.examination_id, e]));
  const covers = (o: SubscriptionOffer) => o.examinations.some((e) => byId.get(e.id)?.body === exam);
  const sorted = exam ? [...offers].sort((a, b) => Number(covers(b)) - Number(covers(a))) : offers;

  if (!sorted.length)
    return (
      <EmptyState
        icon={Hourglass}
        title="Subscriptions are not on sale yet"
        description="We are still preparing the question bank. You can browse our PDF packs in the meantime."
        action={<Button asChild><Link href="/materials">Browse PDF packs</Link></Button>}
      />
    );

  return (
    <>
      <VerificationBanner />
      <ul className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
        {sorted.map((offer) => {
          const exams = offer.examinations.map((e) => byId.get(e.id)).filter((e): e is CatalogueExam => !!e);
          const open = exams.some((e) => e.subjects.some((s) => s.has_questions));
          return (
            <li key={offer.id}>
              <Card className={cn("flex h-full flex-col p-6", exam && covers(offer) && "border-emerald-700")}>
                <h2 className="text-lg font-semibold text-navy-950">{offer.name}</h2>
                <p className="mt-3">
                  <Price kobo={offer.price_kobo} className="text-3xl" />
                  <span className="ml-1.5 text-sm text-slate-600">for {days(offer.duration_days)}</span>
                </p>
                {offer.duration_days > 1 ? <p className="mt-1 text-sm font-medium text-emerald-800">About {perDay(offer)} a day</p> : null}
                <ul className="mt-5 space-y-2.5 text-sm text-slate-700">
                  {exams.map((e) => {
                    const ready = e.subjects.filter((s) => s.has_questions).length;
                    return (
                      <li key={e.examination_id} className="flex items-start gap-2">
                        <CircleCheck className={cn("mt-0.5 size-4 shrink-0", ready ? "text-emerald-700" : "text-slate-400")} aria-hidden />
                        <span>
                          <span className="font-medium text-navy-950">{e.body}</span>: {ready} of {e.subjects.length} subjects open for practice
                        </span>
                      </li>
                    );
                  })}
                </ul>
                <div className="mt-auto pt-6">
                  <Button
                    className="w-full"
                    disabled={!open || status === "loading"}
                    onClick={() =>
                      user ? setChosen(offer) : router.push(`/login?next=${encodeURIComponent(`${pathname}${exam ? `?exam=${exam}` : ""}`)}`)
                    }
                  >
                    {!open ? "Questions coming soon" : user ? "Choose this plan" : "Sign in to choose"}
                  </Button>
                </div>
              </Card>
            </li>
          );
        })}
      </ul>
      <p className="mt-6 flex items-start gap-2 text-sm text-slate-600">
        <Lock className="mt-0.5 size-4 shrink-0" aria-hidden />
        You pay once for each period. We never charge your card automatically. PDF packs are sold separately.
      </p>
      {chosen ? <ConfirmPlan offer={chosen} onClose={() => setChosen(null)} onStale={() => { setChosen(null); void reload(); }} /> : null}
    </>
  );
}

function ConfirmPlan({ offer, onClose, onStale }: { offer: SubscriptionOffer; onClose: () => void; onStale: () => void }) {
  const { user } = useSession();
  const quote = useAsync(() => quotePlan(offer.id), [offer.id]);
  const { pay, paying, error: payError } = usePayOrder();
  const [accepted, setAccepted] = React.useState(false);
  const [ordering, setOrdering] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [stale, setStale] = React.useState(false);

  async function buy() {
    const operation = `subscription:${offer.id}:${offer.price_kobo}`;
    setError(null);
    setOrdering(true);
    try {
      const order = await orderPlan(offer.id, offer.price_kobo, idempotencyKeyFor(operation));
      settleIdempotencyKey(operation);
      await pay(order);
    } catch (e) {
      const err = e instanceof ApiError ? e : null;
      if (err && !err.outcomeUnknown) settleIdempotencyKey(operation);
      setStale(err?.code === "PRICE_CHANGED" || err?.code === "PLAN_UNAVAILABLE");
      setError(
        err?.outcomeUnknown
          ? "We couldn't confirm your order. Trying again is safe. You won't be charged twice."
          : (err?.message ?? "We couldn't create your order. Please try again."),
      );
    } finally {
      setOrdering(false);
    }
  }

  const message = error ?? payError?.message;
  return (
    <Modal open onOpenChange={(o) => !o && onClose()} title={offer.name} description={`${days(offer.duration_days)} of examination practice`}>
      <dl className="space-y-2 rounded-lg border border-border bg-slate-50 p-4 text-sm">
        <Line label="Price">{formatNaira(offer.price_kobo)}</Line>
        <Line label="Examinations">{offer.examinations.map((e) => e.name).join(", ")}</Line>
        {quote.loading ? <Skeleton className="h-10 w-full" /> : quote.data ? (
          <>
            <Line label="Starts">{quote.data.extends_current ? formatDateTime(quote.data.starts_at) : "When your payment is confirmed"}</Line>
            <Line label="Ends">{quote.data.extends_current ? formatDateTime(quote.data.ends_at) : `${days(offer.duration_days)} after it starts`}</Line>
          </>
        ) : null}
      </dl>
      {quote.data?.extends_current ? (
        <Alert tone="info" className="mt-4" icon={<CalendarDays aria-hidden />}>
          You already have a subscription. This one starts when it ends, so you lose no days.
        </Alert>
      ) : null}
      <label className="mt-4 flex items-start gap-2.5 text-sm text-slate-700">
        <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-emerald-700" />
        <span>
          I agree to the <Link href="/legal/terms" target="_blank" className="font-medium text-emerald-800 underline underline-offset-4">terms</Link> and{" "}
          <Link href="/legal/refunds" target="_blank" className="font-medium text-emerald-800 underline underline-offset-4">refund policy</Link>.
        </span>
      </label>
      {message ? (
        <Alert tone="danger" role="alert" className="mt-4" icon={<CircleAlert aria-hidden />} title="Payment not started">
          {message}
          {stale ? <button type="button" onClick={onStale} className="mt-1 block font-semibold underline underline-offset-4">Show the current plans</button> : null}
        </Alert>
      ) : null}
      <Button size="lg" className="mt-5 w-full" disabled={!accepted || !user?.verified_at || stale} loading={ordering || paying} onClick={buy}>
        {ordering || paying ? "Opening Paystack…" : `Pay ${formatNaira(offer.price_kobo)}`}
      </Button>
      {!user?.verified_at ? <p className="mt-2 text-sm text-red-700">Verify your email address before you pay.</p> : null}
    </Modal>
  );
}

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-6">
      <dt className="shrink-0 text-slate-600">{label}</dt>
      <dd className="text-right font-medium text-navy-950">{children}</dd>
    </div>
  );
}
