import type { Metadata } from "next";
import { Container } from "@/components/ui/primitives";
import { SessionView } from "@/features/practice/components/session-view";

export const metadata: Metadata = { title: "Practice session", robots: { index: false } };

export default async function SessionPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Container className="py-6 lg:py-8">
      <SessionView sessionId={(await params).id} />
    </Container>
  );
}
