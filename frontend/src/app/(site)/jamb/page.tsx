import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";

export const metadata: Metadata = {
  title: "JAMB UTME past questions and practice packs",
  description: "JAMB UTME past questions, subject practice and CBT-style mock tests with worked answers, for every UTME subject.",
  alternates: { canonical: "/jamb" },
};

const POINTS = ["Past questions with worked answers", "All core UTME subjects", "CBT-style timed practice"];

export default async function JambPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "JAMB" }]}
        eyebrow="JAMB UTME"
        title="JAMB UTME past questions and practice"
        description={
          <>
            Prepare for the Unified Tertiary Matriculation Examination with subject-by-subject past questions, worked
            answers and timed CBT practice.
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-navy-900">
              {POINTS.map((p) => (
                <li key={p} className="flex items-center gap-1.5"><CheckCircle2 className="size-4 text-emerald-700" aria-hidden /> {p}</li>
              ))}
            </ul>
          </>
        }
      />
      <CatalogueBrowser searchParams={await searchParams} basePath="/jamb" lockedCategory="jamb" />
    </>
  );
}
