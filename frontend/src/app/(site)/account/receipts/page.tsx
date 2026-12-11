import type { Metadata } from "next";
import { ReceiptsView } from "@/features/account/components/account-views";

export const metadata: Metadata = { title: "Receipts" };

export default function ReceiptsPage() {
  return <ReceiptsView />;
}
