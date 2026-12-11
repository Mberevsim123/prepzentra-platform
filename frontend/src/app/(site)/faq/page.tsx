import type { Metadata } from "next";
import Link from "next/link";
import { PageHeader } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Accordion } from "@/components/ui/overlays";
import { Card, Container } from "@/components/ui/primitives";
import { FAQ_ITEMS } from "@/features/content/faq";

export const metadata: Metadata = {
  title: "Frequently asked questions",
  description: "Answers about buying study materials, payments, downloads and your PrepZentra account.",
  alternates: { canonical: "/faq" },
};

const GROUPS = ["Buying", "Payments", "Access", "Account"] as const;

export default function FaqPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQ_ITEMS.filter((i) => typeof i.a === "string").map((i) => ({
      "@type": "Question",
      name: i.q,
      acceptedAnswer: { "@type": "Answer", text: i.a },
    })),
  };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <PageHeader breadcrumbs={[{ label: "Home", href: "/" }, { label: "FAQ" }]} title="Frequently asked questions" />
      <Container className="grid gap-10 py-8 lg:grid-cols-[12rem_1fr] lg:py-10">
        <nav aria-label="FAQ sections" className="hidden lg:block">
          <ul className="sticky top-24 space-y-1 text-sm">
            {GROUPS.map((g) => (
              <li key={g}>
                <a href={`#${g.toLowerCase()}`} className="block rounded-md px-3 py-2 text-slate-700 hover:bg-slate-100 hover:text-navy-950">
                  {g}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="max-w-3xl space-y-10">
          {GROUPS.map((g) => {
            const items = FAQ_ITEMS.filter((i) => i.group === g);
            if (!items.length) return null;
            return (
              <section key={g} id={g.toLowerCase()} aria-labelledby={`${g}-heading`} className="scroll-mt-24">
                <h2 id={`${g}-heading`} className="mb-3 text-lg font-semibold text-navy-950">
                  {g}
                </h2>
                <Accordion items={items} />
              </section>
            );
          })}
          <Card className="flex flex-col gap-4 p-6 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="font-semibold text-navy-950">Still need help?</h2>
              <p className="text-sm text-slate-600">Our support team can look up your order directly.</p>
            </div>
            <Button asChild variant="navy">
              <Link href="/contact">Contact support</Link>
            </Button>
          </Card>
        </div>
      </Container>
    </>
  );
}
