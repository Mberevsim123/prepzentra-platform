import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader, SectionHeading } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { listCategories } from "@/features/catalogue/api";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { getCatalogue } from "../api";
import { EXAMS, type ExamSlug } from "../exams";
import { SubjectPicker } from "./subject-picker";

const POINTS = ["Marked straight away", "Every answer explained", "Timed mock examinations"];

export const examMetadata = (slug: ExamSlug): Metadata => ({
  title: EXAMS[slug].title,
  description: EXAMS[slug].description,
  alternates: { canonical: `/${slug}` },
});

/** One page for JAMB, WAEC and NECO: online practice first, then the PDF packs, which are sold separately. */
export async function ExamSection({ slug, searchParams }: { slug: ExamSlug; searchParams: SearchParams }) {
  const words = EXAMS[slug];
  const [catalogue, categories] = await Promise.all([getCatalogue().catch(() => null), listCategories().catch(() => [])]);
  const exam = catalogue?.find((e) => e.body === words.body) ?? null;
  const hasPacks = categories.some((c) => c.slug === words.category);
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: words.label }]}
        eyebrow={words.eyebrow}
        title={words.title}
        description={
          <>
            {words.description}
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
      <Container className="py-8 lg:py-10">
        <SubjectPicker exam={exam} label={words.label} />
      </Container>
      {hasPacks ? (
        <section aria-labelledby="packs-heading" className="border-t border-border">
          <Container className="pt-8 lg:pt-10">
            <SectionHeading
              id="packs-heading"
              title={`${words.label} PDF packs to download`}
              description="Bought one at a time and kept in your library. Packs and practice subscriptions are separate: buying one does not include the other."
            />
          </Container>
          <CatalogueBrowser searchParams={searchParams} basePath={`/${slug}`} lockedCategory={words.category} />
        </section>
      ) : null}
    </>
  );
}
