import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";

export const metadata: Metadata = {
  title: "School of Nursing entrance exam materials",
  description: "Past questions with worked answers, study plans and mock papers for School of Nursing and Midwifery entrance examinations.",
  alternates: { canonical: "/nursing" },
};

const POINTS = ["Organised by subject and year", "Worked answers, not just letters", "Oral interview guidance included"];

export default async function NursingPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "School of Nursing" }]}
        eyebrow="School of Nursing & Midwifery"
        title="Nursing entrance examination materials"
        description={
          <>
            Prepare for English, Mathematics, Biology, Chemistry, Physics and General Paper with packs built for your school.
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
      <CatalogueBrowser searchParams={await searchParams} basePath="/nursing" lockedCategory="school-of-nursing" />
    </>
  );
}
