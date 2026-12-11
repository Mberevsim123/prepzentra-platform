import type { Metadata } from "next";
import { JobsSection } from "@/features/admin/sections/content";

export const metadata: Metadata = { title: "Job updates" };

export default function Page() {
  return <JobsSection />;
}
