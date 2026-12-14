"use client";

import { Bookmark, FileText, ShoppingCart, Tag, Trash2, Undo2, X } from "lucide-react";
import * as React from "react";
import Link from "next/link";
import { EmptyState, Price } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Input, Skeleton } from "@/components/ui/primitives";
import { RequireAuth } from "@/features/auth/require-auth";
import type { CartItem } from "@/lib/api/types";
import { useCart } from "../cart-provider";
import { OrderSummary } from "./order-summary";

export function CartView() {
  return (
    <RequireAuth>
      <CartContents />
    </RequireAuth>
  );
}

function CartContents() {
  const { cart, loading } = useCart();

  if (loading && !cart) {
    return (
      <div className="grid gap-8 lg:grid-cols-[1fr_22rem]" aria-busy="true">
        <div className="space-y-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
        <Skeleton className="h-56 w-full" />
      </div>
    );
  }

  const active = cart?.items.filter((i) => !i.saved_for_later) ?? [];
  const saved = cart?.items.filter((i) => i.saved_for_later) ?? [];
  const blocked = active.some((i) => !i.available);

  if (!active.length && !saved.length) {
    return (
      <EmptyState
        icon={ShoppingCart}
        title="Your cart is empty"
        description="Browse nursing entrance and aptitude test packs. Every pack has a free preview before you buy."
        action={
          <Button asChild>
            <Link href="/materials">Browse materials</Link>
          </Button>
        }
      />
    );
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem] lg:items-start">
      <div className="space-y-8">
        <section aria-labelledby="cart-items">
          <h2 id="cart-items" className="sr-only">
            Items for checkout
          </h2>
          {active.length ? (
            <ul className="space-y-3">
              {active.map((item) => (
                <CartLine key={item.id} item={item} />
              ))}
            </ul>
          ) : (
            <p className="rounded-lg border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-600">
              Nothing ready for checkout. Move a saved item back to your cart to continue.
            </p>
          )}
        </section>
        {saved.length ? (
          <section aria-labelledby="saved-items">
            <h2 id="saved-items" className="text-base font-semibold text-navy-950">
              Saved for later ({saved.length})
            </h2>
            <ul className="mt-3 space-y-3">
              {saved.map((item) => (
                <CartLine key={item.id} item={item} />
              ))}
            </ul>
          </section>
        ) : null}
      </div>

      {cart ? (
        <div className="lg:sticky lg:top-24">
          {blocked ? (
            <Alert tone="warning" className="mb-4" title="An item is unavailable">
              Remove it or save it for later to continue to checkout.
            </Alert>
          ) : null}
          <OrderSummary subtotalKobo={cart.subtotal_kobo} discountKobo={cart.discount_kobo} totalKobo={cart.total_kobo}>
            <DiscountCode />
            {active.length && !blocked ? (
              <Button asChild size="lg" className="w-full">
                <Link href="/checkout">Continue to checkout</Link>
              </Button>
            ) : (
              <Button size="lg" className="w-full" disabled>
                Continue to checkout
              </Button>
            )}
          </OrderSummary>
        </div>
      ) : null}
    </div>
  );
}

function CartLine({ item }: { item: CartItem }) {
  const { remove, saveForLater, pending } = useCart();
  const busy = pending === item.id;
  return (
    <li>
      <Card className="flex gap-4 p-4">
        <span className="flex size-14 shrink-0 items-center justify-center rounded-md bg-navy-50 text-navy-700">
          <FileText className="size-6" aria-hidden />
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <Link href={`/materials/${item.slug}`} className="font-medium text-navy-950 hover:underline underline-offset-4">
              {item.title}
            </Link>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-slate-600">
              <span>{item.file_ready ? "PDF · available after payment" : "PDF · we will prepare it after your order"}</span>
              {!item.available ? <Badge tone="danger">Unavailable</Badge> : null}
            </div>
            <div className="mt-2 flex flex-wrap gap-1">
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => saveForLater(item, !item.saved_for_later)}>
                {item.saved_for_later ? <Undo2 /> : <Bookmark />}
                {item.saved_for_later ? "Move to cart" : "Save for later"}
              </Button>
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => remove(item)} aria-label={`Remove ${item.title}`}>
                <Trash2 /> Remove
              </Button>
            </div>
          </div>
          <Price kobo={item.unit_price_kobo} className="text-base sm:text-right" />
        </div>
      </Card>
    </li>
  );
}

function DiscountCode() {
  const { cart, applyDiscount, clearDiscount, pending } = useCart();
  const [code, setCode] = React.useState("");
  const busy = pending === "discount";
  if (!cart) return null;

  if (cart.discount_code) {
    return (
      <div className="mb-4">
        <div className="flex items-center justify-between rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm">
          <span className="inline-flex items-center gap-2 font-medium text-emerald-900">
            <Tag className="size-4" aria-hidden /> {cart.discount_code}
          </span>
          <button type="button" onClick={() => clearDiscount()} disabled={busy} className="rounded p-1 text-emerald-900 hover:bg-emerald-100" aria-label="Remove discount code">
            <X className="size-4" aria-hidden />
          </button>
        </div>
        {cart.discount_error ? <p className="mt-1.5 text-sm text-amber-800" role="status">{cart.discount_error}</p> : null}
      </div>
    );
  }

  return (
    <form
      className="mb-4"
      onSubmit={async (e) => {
        e.preventDefault();
        if (code.trim().length >= 3 && (await applyDiscount(code.trim()))) setCode("");
      }}
    >
      <label htmlFor="discount" className="text-sm font-medium text-navy-900">Discount code</label>
      <div className="mt-1.5 flex gap-2">
        <Input id="discount" value={code} onChange={(e) => setCode(e.target.value.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 40))} autoComplete="off" className="uppercase" />
        <Button type="submit" variant="outline" loading={busy} disabled={code.trim().length < 3}>Apply</Button>
      </div>
    </form>
  );
}
