import type { Metadata } from "next";
import { ReconciliationSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Reconciliation" };

export default function Page() {
  return <ReconciliationSection />;
}
