import type { Metadata } from "next";
import { Container } from "@/components/ui/primitives";
import { SetupView } from "@/features/practice/components/setup-view";

export const metadata: Metadata = { title: "Start practising", robots: { index: false } };

export default async function SubjectPage({ params }: { params: Promise<{ examId: string; subjectId: string }> }) {
  return (
    <Container className="py-8 lg:py-10">
      <SetupView {...await params} />
    </Container>
  );
}
