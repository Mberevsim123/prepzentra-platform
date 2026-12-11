import type { Metadata } from "next";
import { ReceiptsSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Receipts" };

export default function Page() {
  return <ReceiptsSection />;
}
