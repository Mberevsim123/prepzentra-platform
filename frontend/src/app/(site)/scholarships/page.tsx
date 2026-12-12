import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { TopicUpdates } from "@/features/jobs/components/topic-updates";

export const metadata: Metadata = {
  title: "Scholarships and admissions in Nigeria",
  description: "Verified scholarship, bursary and admission announcements for Nigerian students, with eligibility, deadlines and official application links.",
  alternates: { canonical: "/scholarships" },
};

const POINTS = ["Verified from official sources", "Eligibility and deadlines up front", "Always free to read and apply"];

export default function ScholarshipsPage() {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Scholarships" }]}
        eyebrow="Scholarships & admissions"
        title="Scholarships and admission updates"
        description={
          <>
            Undergraduate, postgraduate and government scholarships, plus admission and screening announcements, summarised with the official link to apply.
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-navy-900">
              {POINTS.map((p) => (
                <li key={p} className="flex items-center gap-1.5"><CheckCircle2 className="size-4 text-emerald-700" aria-hidden /> {p}</li>
              ))}
            </ul>
          </>
        }
      />
      <Container className="py-8 lg:py-10">
        <TopicUpdates topic="admissions-scholarships" title="Latest scholarships and admissions" limit={12}
          emptyText="New scholarships are posted as soon as official announcements are verified. Check back soon." />
      </Container>
    </>
  );
}
