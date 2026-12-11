import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { PageHeader } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { getPage } from "@/features/content/api";
import { LEGAL_DOCS } from "@/features/content/legal";
import { formatDate } from "@/lib/utils";

type Props = { params: Promise<{ slug: string }> };

/** Policy pages come from the CMS (GET /pages/{slug}); the side navigation lists the core policies. */
export const revalidate = 600;
export const generateStaticParams = () => LEGAL_DOCS.map((d) => ({ slug: d.slug }));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const page = await getPage((await params).slug);
  if (!page) return { title: "Page not found" };
  const summary = LEGAL_DOCS.find((d) => d.slug === page.slug)?.summary;
  return { title: page.title, description: summary, alternates: { canonical: `/legal/${page.slug}` } };
}

export default async function LegalPage({ params }: Props) {
  const page = await getPage((await params).slug);
  if (!page) notFound();
  return (
    <>
      <PageHeader breadcrumbs={[{ label: "Home", href: "/" }, { label: page.title }]} title={page.title} />
      <Container className="grid gap-10 py-8 lg:grid-cols-[1fr_14rem] lg:py-10">
        <article className="max-w-3xl">
          <p className="text-sm text-slate-600">Last updated {formatDate(page.updated_at)}</p>
          {/* Body HTML is sanitised server-side by the backend (allow-listed tags only). */}
          <div className="prose-content mt-4" dangerouslySetInnerHTML={{ __html: page.body ?? "" }} />
        </article>
        <nav aria-label="Policies" className="lg:sticky lg:top-24 lg:self-start">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-600">Policies</p>
          <ul className="mt-2 space-y-1 text-sm">
            {LEGAL_DOCS.map((d) => (
              <li key={d.slug}>
                <Link
                  href={`/legal/${d.slug}`}
                  aria-current={d.slug === page.slug ? "page" : undefined}
                  className="block rounded-md px-3 py-2 text-slate-700 hover:bg-slate-100 aria-[current=page]:bg-sun-50 aria-[current=page]:font-semibold aria-[current=page]:text-navy-950 aria-[current=page]:shadow-[inset_3px_0_0_var(--color-sun-500)]"
                >
                  {d.title}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </Container>
    </>
  );
}
