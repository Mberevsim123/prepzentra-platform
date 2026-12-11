import type { Metadata } from "next";
import { OrdersSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Orders" };

export default function Page() {
  return <OrdersSection />;
}
