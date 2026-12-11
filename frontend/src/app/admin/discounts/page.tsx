import type { Metadata } from "next";
import { DiscountsSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Discount codes" };

export default function Page() {
  return <DiscountsSection />;
}
