import type { Metadata } from "next";
import { PagesSection } from "@/features/admin/sections/content";

export const metadata: Metadata = { title: "Pages" };

export default function Page() {
  return <PagesSection />;
}
