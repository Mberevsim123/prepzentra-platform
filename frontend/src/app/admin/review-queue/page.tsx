import type { Metadata } from "next";
import { ReviewQueueSection } from "@/features/admin/sections/catalogue";

export const metadata: Metadata = { title: "Review queue" };

export default function Page() {
  return <ReviewQueueSection />;
}
