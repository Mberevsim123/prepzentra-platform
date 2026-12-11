import type { Metadata } from "next";
import { SupportSection } from "@/features/admin/sections/people";

export const metadata: Metadata = { title: "Support" };

export default function Page() {
  return <SupportSection />;
}
