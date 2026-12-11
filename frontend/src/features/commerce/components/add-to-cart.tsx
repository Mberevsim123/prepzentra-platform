"use client";

import { Check, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { Button, type ButtonProps } from "@/components/ui/button";
import { useCart } from "@/features/commerce/cart-provider";

export function AddToCartButton({
  productId,
  title,
  ...props
}: { productId: string; title: string } & Omit<ButtonProps, "onClick">) {
  const { cart, add, pending } = useCart();
  const inCart = cart?.items.some((i) => i.product_id === productId && !i.saved_for_later);
  if (inCart) {
    return (
      <Button asChild variant="outline" {...props}>
        <Link href="/cart">
          <Check className="text-emerald-700" /> In your cart — view cart
        </Link>
      </Button>
    );
  }
  return (
    <Button loading={pending === productId} onClick={() => add(productId, title)} {...props}>
      {pending === productId ? null : <ShoppingCart />} Add to cart
    </Button>
  );
}
