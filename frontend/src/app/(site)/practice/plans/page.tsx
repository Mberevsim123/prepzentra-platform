import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { getCatalogue, listOffers } from "@/features/practice/api";
import { PlansView } from "@/features/practice/components/plans-view";

export const metadata: Metadata = {
  title: "Examination practice plans",
  description: "Subscribe to practise JAMB, WAEC and NECO objective questions online, with marking, explanations and timed mocks.",
  alternates: { canonical: "/practice/plans" },
};

export default async function PlansPage({ searchParams }: { searchParams: Promise<{ exam?: string | string[] }> }) {
  const [{ exam }, offers, catalogue] = await Promise.all([searchParams, listOffers().catch(() => null), getCatalogue().catch(() => null)]);
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Practice plans" }]}
        title="Examination practice plans"
        description="Practise online with every answer marked and explained, take timed mocks and follow your progress."
      />
      <Container className="py-6 lg:py-10">
        <PlansView exam={typeof exam === "string" ? exam.toUpperCase() : ""} offers={offers} catalogue={catalogue} />
      </Container>
    </>
  );
}
