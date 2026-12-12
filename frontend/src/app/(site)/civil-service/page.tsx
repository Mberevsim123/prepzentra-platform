import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { TopicUpdates } from "@/features/jobs/components/topic-updates";

export const metadata: Metadata = {
  title: "Civil service recruitment and exam preparation",
  description: "Federal and state civil service recruitment updates, promotion exam guidance and practice materials for Nigerian candidates.",
  alternates: { canonical: "/civil-service" },
};

const POINTS = ["Federal and state openings", "Promotion and entrance exam practice", "Official application links only"];

export default async function CivilServicePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Civil Service" }]}
        eyebrow="Civil service"
        title="Civil service recruitment and exams"
        description={
          <>
            Openings from federal and state commissions, agencies and parastatals, with practice materials for recruitment and promotion examinations.
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-navy-900">
              {POINTS.map((p) => (
                <li key={p} className="flex items-center gap-1.5"><CheckCircle2 className="size-4 text-emerald-700" aria-hidden /> {p}</li>
              ))}
            </ul>
          </>
        }
      />
      <Container className="pt-8 lg:pt-10">
        <TopicUpdates topic="civil-service" title="Latest civil service updates" limit={3}
          emptyText="Civil service openings are posted as official announcements are verified." />
      </Container>
      <CatalogueBrowser searchParams={await searchParams} basePath="/civil-service" lockedCategory="civil-service" />
    </>
  );
}
