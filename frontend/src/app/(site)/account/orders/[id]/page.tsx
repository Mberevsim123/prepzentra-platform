import type { Metadata } from "next";
import { OrderDetailView } from "@/features/account/components/account-views";

export const metadata: Metadata = { title: "Order details" };

export default async function OrderPage({ params }: { params: Promise<{ id: string }> }) {
  return <OrderDetailView orderId={(await params).id} />;
}
