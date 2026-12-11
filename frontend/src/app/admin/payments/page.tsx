import type { Metadata } from "next";
import { PaymentsSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Payments" };

export default function Page() {
  return <PaymentsSection />;
}
