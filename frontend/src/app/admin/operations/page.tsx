import type { Metadata } from "next";
import { OperationsSection } from "@/features/admin/sections/system";

export const metadata: Metadata = { title: "Background jobs" };

export default function Page() {
  return <OperationsSection />;
}
