import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { CartView } from "@/features/commerce/components/cart-view";

export const metadata: Metadata = { title: "Your cart", robots: { index: false } };

export default function CartPage() {
  return (
    <>
      <PageHeader breadcrumbs={[{ label: "Home", href: "/" }, { label: "Cart" }]} title="Your cart" />
      <Container className="py-8 lg:py-10">
        <CartView />
      </Container>
    </>
  );
}
