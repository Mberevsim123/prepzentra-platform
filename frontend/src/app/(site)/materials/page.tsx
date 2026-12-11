import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";

export const metadata: Metadata = {
  title: "All examination materials",
  description: "Search and filter School of Nursing, job aptitude-test and civil service preparation materials with free previews.",
  alternates: { canonical: "/materials" },
};

export default async function MaterialsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "All materials" }]}
        title="Examination materials"
        description="Every pack lists its page count, last update and a free preview, so you know exactly what you are buying."
      />
      <CatalogueBrowser searchParams={await searchParams} basePath="/materials" />
    </>
  );
}
