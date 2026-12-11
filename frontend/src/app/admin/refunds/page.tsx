import type { Metadata } from "next";
import { RefundsSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Refunds" };

export default function Page() {
  return <RefundsSection />;
}
