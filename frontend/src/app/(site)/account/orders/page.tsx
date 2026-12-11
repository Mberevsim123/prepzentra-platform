import type { Metadata } from "next";
import { OrdersView } from "@/features/account/components/account-views";

export const metadata: Metadata = { title: "Orders" };

export default function OrdersPage() {
  return <OrdersView />;
}
