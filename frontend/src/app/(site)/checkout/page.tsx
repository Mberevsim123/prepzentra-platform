import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { CheckoutView } from "@/features/commerce/components/checkout-view";

export const metadata: Metadata = { title: "Checkout", robots: { index: false } };

export default function CheckoutPage() {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Cart", href: "/cart" }, { label: "Checkout" }]}
        title="Checkout"
        description="Review your order, then pay securely on Paystack. Your materials unlock as soon as the payment is confirmed."
      />
      <Container className="py-8 lg:py-10">
        <CheckoutView />
      </Container>
    </>
  );
}
