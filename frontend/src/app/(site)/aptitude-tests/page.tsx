import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";

export const metadata: Metadata = {
  title: "Job aptitude test preparation packs",
  description: "Numerical, verbal and abstract reasoning practice in current recruitment CBT formats, with worked solutions and timed mocks.",
  alternates: { canonical: "/aptitude-tests" },
};

const POINTS = ["Current CBT formats", "Worked solutions for every question", "Timed mock tests"];

export default async function AptitudePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Job aptitude tests" }]}
        eyebrow="Recruitment & graduate assessments"
        title="Job aptitude test materials"
        description={
          <>
            Practise the numerical, verbal and abstract reasoning sections employers use to shortlist candidates.
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-navy-900">
              {POINTS.map((p) => (
                <li key={p} className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-4 text-emerald-700" aria-hidden /> {p}
                </li>
              ))}
            </ul>
          </>
        }
      />
      <CatalogueBrowser searchParams={await searchParams} basePath="/aptitude-tests" lockedCategory="job-aptitude-tests" />
    </>
  );
}
