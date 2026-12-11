import type { Metadata } from "next";
import { Suspense } from "react";
import { Container, Skeleton } from "@/components/ui/primitives";
import { PaymentStatusView } from "@/features/commerce/components/payment-status-view";

export const metadata: Metadata = { title: "Payment status", robots: { index: false } };

export default function CheckoutCompletePage() {
  return (
    <Container className="max-w-2xl py-12 lg:py-16">
      <Suspense fallback={<Skeleton className="h-72 w-full" />}>
        <PaymentStatusView />
      </Suspense>
    </Container>
  );
}
