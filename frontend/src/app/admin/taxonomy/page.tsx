import type { Metadata } from "next";
import { TaxonomySection } from "@/features/admin/sections/catalogue";

export const metadata: Metadata = { title: "Categories & partners" };

export default function Page() {
  return <TaxonomySection />;
}
