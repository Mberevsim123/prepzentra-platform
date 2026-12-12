import { CheckCircle2, Eye } from "lucide-react";
import type { Metadata } from "next";
import { PageHeader } from "@/components/shared";
import { Alert, Container } from "@/components/ui/primitives";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";

export const metadata: Metadata = {
  title: "JAMB UTME free practice tests and past questions",
  description: "Free JAMB UTME practice: preview real pages from every pack before you buy, then study full past questions with worked answers.",
  alternates: { canonical: "/jamb" },
};

const POINTS = ["Free preview pages on every pack", "UTME subjects with worked answers", "CBT-style practice"];

export default async function JambPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "JAMB free tests" }]}
        eyebrow="JAMB UTME & WAEC"
        title="JAMB free tests and practice packs"
        description={
          <>
            Start free with the preview pages on each pack, then unlock the full past questions and worked answers when you are ready.
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm font-medium text-navy-900">
              {POINTS.map((p) => (
                <li key={p} className="flex items-center gap-1.5"><CheckCircle2 className="size-4 text-emerald-700" aria-hidden /> {p}</li>
              ))}
            </ul>
          </>
        }
      />
      <Container className="pt-6">
        <Alert tone="info" icon={<Eye aria-hidden />} title="Try before you pay">
          Open any pack and use <strong>Free preview</strong> to read sample questions at no cost.
        </Alert>
      </Container>
      <CatalogueBrowser searchParams={await searchParams} basePath="/jamb" lockedCategory="jamb-waec" />
    </>
  );
}
