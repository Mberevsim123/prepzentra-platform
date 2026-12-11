"use client";

import { useRouter } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import type { Cart, CartItem } from "@/lib/api/types";
import * as commerce from "./api";

interface CartValue {
  cart: Cart | null;
  loading: boolean;
  /** Number of items that will be charged (saved-for-later lines excluded). */
  count: number;
  pending: string | null;
  add: (productId: string, title: string) => Promise<void>;
  remove: (item: CartItem) => Promise<void>;
  saveForLater: (item: CartItem, saved: boolean) => Promise<void>;
  reload: () => Promise<void>;
  /** Resolves true when the server accepted the code. */
  applyDiscount: (code: string) => Promise<boolean>;
  clearDiscount: () => Promise<void>;
}

const CartContext = React.createContext<CartValue | null>(null);

export function CartProvider({ children }: { children: React.ReactNode }) {
  const { status } = useSession();
  const router = useRouter();
  const [cart, setCart] = React.useState<Cart | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [pending, setPending] = React.useState<string | null>(null);

  const reload = React.useCallback(async () => {
    if (status !== "authenticated") {
      setCart(null);
      setLoading(status === "loading");
      return;
    }
    setLoading(true);
    try {
      setCart(await commerce.getCart());
    } catch {
      setCart(null);
    } finally {
      setLoading(false);
    }
  }, [status]);

  React.useEffect(() => {
    void reload();
  }, [reload]);

  const run = React.useCallback(async (key: string, op: () => Promise<Cart>, success?: string) => {
    setPending(key);
    try {
      setCart(await op());
      if (success) toast.success(success);
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "We couldn't update your cart. Please try again.");
    } finally {
      setPending(null);
    }
  }, []);

  const add = React.useCallback(
    async (productId: string, title: string) => {
      if (status !== "authenticated") {
        toast.info("Sign in to add materials to your cart.");
        router.push(`/login?next=${encodeURIComponent(window.location.pathname)}`);
        return;
      }
      await run(productId, () => commerce.addToCart(productId), `Added “${title}” to your cart.`);
    },
    [router, run, status],
  );

  const value = React.useMemo<CartValue>(
    () => ({
      cart,
      loading,
      pending,
      count: cart?.items.filter((i) => !i.saved_for_later && i.available).length ?? 0,
      add,
      remove: (item) => run(item.id, () => commerce.removeFromCart(item), "Removed from your cart."),
      saveForLater: (item, saved) => run(item.id, () => commerce.setSavedForLater(item, saved)),
      reload,
      applyDiscount: async (code) => {
        setPending("discount");
        try {
          setCart(await commerce.applyDiscount(code));
          return true;
        } catch (error) {
          toast.error(error instanceof ApiError ? error.message : "We couldn't apply that code.");
          return false;
        } finally {
          setPending(null);
        }
      },
      clearDiscount: () => run("discount", () => commerce.removeDiscount(), "Discount removed."),
    }),
    [cart, loading, pending, add, run, reload],
  );
  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartValue {
  const ctx = React.useContext(CartContext);
  if (!ctx) throw new Error("useCart must be used inside <CartProvider>");
  return ctx;
}
