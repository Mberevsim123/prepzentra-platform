"use client";

import type * as React from "react";
import { Toaster } from "sonner";
import { SessionProvider } from "@/features/auth/session-provider";
import { CartProvider } from "@/features/commerce/cart-provider";

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
      <CartProvider>
        {children}
        <Toaster position="top-center" richColors closeButton toastOptions={{ duration: 4500 }} />
      </CartProvider>
    </SessionProvider>
  );
}
