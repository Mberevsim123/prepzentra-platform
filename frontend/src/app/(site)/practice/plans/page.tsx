import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/shared";
import { Container, Skeleton } from "@/components/ui/primitives";
import { PlansView } from "@/features/practice/components/plans-view";

export const metadata: Metadata = {
  title: "Examination practice plans",
  description: "Subscribe to practise JAMB, WAEC and NECO objective questions online, with marking, explanations and timed mocks.",
  alternates: { canonical: "/practice/plans" },
};

export default function PlansPage() {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Practice plans" }]}
        title="Examination practice plans"
        description="Practise online with every answer marked and explained, take timed mocks and follow your progress."
      />
      <Container className="py-8 lg:py-10">
        <Suspense fallback={<Skeleton className="h-72 w-full" />}>
          <PlansView />
        </Suspense>
      </Container>
    </>
  );
}
