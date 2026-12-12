import {
  CalendarClock,
  CheckCircle2,
  Download,
  Eye,
  FileText,
  Layers,
  Library,
  Lock,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Breadcrumbs, Price, SectionHeading } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Badge, Card, Container } from "@/components/ui/primitives";
import { getProduct, listProducts, previewFileUrl } from "@/features/catalogue/api";
import { isRecentlyUpdated, ProductCover, ProductGrid } from "@/features/catalogue/components/product-card";
import { AddToCartButton } from "@/features/commerce/components/add-to-cart";
import { config } from "@/lib/config";
import { formatDate } from "@/lib/utils";

type Props = { params: Promise<{ slug: string }> };

/**
 * Incremental static regeneration: each product page is rendered on its first visit, then served from the cache
 * for everyone and refreshed in the background at most every 5 minutes (no per-request rendering under load).
 */
export const revalidate = 60;

/** Categories with their own menu page: breadcrumbs link there rather than to the filtered catalogue. */
const CATEGORY_PAGES: Record<string, string> = {
  "school-of-nursing": "/nursing",
  "job-aptitude-tests": "/aptitude-tests",
  "civil-service": "/civil-service",
  jamb: "/jamb",
};

export async function generateStaticParams(): Promise<{ slug: string }[]> {
  return []; // nothing at build time; pages are generated on demand and cached
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const product = await getProduct((await params).slug);
  if (!product) return { title: "Material not found" };
  const title = product.seo_title || product.title;
  const description = product.meta_description || product.summary || undefined;
  return {
    // An SEO title already names the brand; the layout template adds it otherwise.
    title: product.seo_title ? { absolute: product.seo_title } : product.title,
    description,
    keywords: [product.focus_keyword, ...(product.tags ?? [])].filter((k): k is string => !!k),
    alternates: { canonical: product.canonical_url || `/materials/${product.slug}` },
    robots: product.noindex ? { index: false, follow: true } : undefined,
    openGraph: { title, description, type: "website" },
  };
}

export default async function ProductPage({ params }: Props) {
  const product = await getProduct((await params).slug);
  if (!product) notFound();

  const related = (
    await listProducts({ category: product.category?.slug, page_size: 5, sort: "-published_at" })
  ).items.filter((p) => p.id !== product.id).slice(0, 4);

  const facts = [
    { icon: FileText, label: "Format", value: "Personalised PDF" },
    { icon: Layers, label: "Length", value: product.page_count ? `${product.page_count} pages` : "—" },
    { icon: CalendarClock, label: "Last updated", value: formatDate(product.published_at) },
    { icon: Library, label: "Delivery", value: "Instantly to your library after payment" },
    { icon: Download, label: "Downloads", value: "Up to 5 downloads, any device" },
  ];

  const highlights = product.highlights ?? [];
  const overview = product.exam_overview ?? {};
  const faqs = product.faqs ?? [];
  const faqLd = faqs.length
    ? {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        mainEntity: faqs.map((f) => ({ "@type": "Question", name: f.question, acceptedAnswer: { "@type": "Answer", text: f.answer } })),
      }
    : null;

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: product.title,
    description: product.meta_description || product.summary,
    sku: product.id,
    brand: { "@type": "Brand", name: config.siteName },
    offers: {
      "@type": "Offer",
      priceCurrency: "NGN",
      price: (product.price_kobo / 100).toFixed(2),
      availability: "https://schema.org/InStock",
      url: `${config.siteUrl}/materials/${product.slug}`,
    },
  };

  return (
    <>
      <script
        type="application/ld+json"
        // Structured data built from our own catalogue fields; `<` is escaped so it cannot close the tag.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }}
      />
      {faqLd ? (
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqLd).replace(/</g, "\\u003c") }} />
      ) : null}
      <Container className="py-6 lg:py-8">
        <Breadcrumbs
          items={[
            { label: "Home", href: "/" },
            ...(product.category
              ? [{ label: product.category.name, href: CATEGORY_PAGES[product.category.slug] ?? `/materials?category=${product.category.slug}` }]
              : []),
            { label: product.title },
          ]}
        />

        <div className="mt-6 grid gap-10 lg:grid-cols-[1fr_22rem] xl:grid-cols-[1fr_24rem]">
          <article className="min-w-0">
            <div className="flex flex-wrap gap-2">
              {product.exam_type ? <Badge tone="navy">{product.exam_type}</Badge> : null}
              {isRecentlyUpdated(product) ? <Badge tone="success">Recently updated</Badge> : null}
            </div>
            <h1 className="mt-3 text-2xl font-bold leading-tight text-navy-950 sm:text-3xl">{product.title}</h1>
            {product.summary ? <p className="mt-3 text-base leading-relaxed text-slate-600">{product.summary}</p> : null}
            <p className="mt-3 text-sm text-slate-600">
              For{" "}
              <span className="font-medium text-navy-900">
                {product.institution?.name ?? product.employer?.name ?? product.category?.name}
              </span>
              {product.exam_year ? ` · ${product.exam_year} edition` : ""}
              {product.job_level ? ` · ${product.job_level}` : ""}
            </p>
            {product.requirements ? <p className="mt-1 text-sm text-slate-600"><span className="font-medium text-navy-900">Requires:</span> {product.requirements}</p> : null}

            {highlights.length ? (
              <section aria-labelledby="highlights" className="mt-6 rounded-lg border border-emerald-200 bg-emerald-50/60 p-5">
                <h2 id="highlights" className="text-base font-semibold text-navy-950">What you get</h2>
                <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                  {highlights.map((h) => (
                    <li key={h} className="flex gap-2 text-sm text-slate-700">
                      <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-hidden />
                      {h}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <div className="mt-6 max-w-[15rem] lg:hidden">
              <ProductCover product={product} />
            </div>

            <section aria-labelledby="previews" className="mt-10">
              <h2 id="previews" className="text-lg font-semibold text-navy-950">
                Free previews
              </h2>
              <p className="mt-1 text-sm text-slate-600">See real pages before you buy — no sign-in needed.</p>
              {product.previews.length ? (
                <ul className="mt-4 grid auto-rows-fr gap-3 sm:grid-cols-2">
                  {product.previews.map((pv) => {
                    const url = pv.has_file ? previewFileUrl(product.slug, pv.id) : null;
                    return (
                      <li key={pv.id}>
                        <Card className="flex h-full flex-col p-4">
                          <div className="flex items-start gap-3">
                            <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-navy-50 text-navy-700">
                              <Eye className="size-5" aria-hidden />
                            </span>
                            <div>
                              <h3 className="font-semibold text-navy-950">{pv.title}</h3>
                              <p className="text-sm text-slate-600">
                                {pv.page_from && pv.page_to ? `Pages ${pv.page_from}–${pv.page_to}` : "Excerpt"}
                              </p>
                            </div>
                          </div>
                          {pv.excerpt ? <p className="mt-3 text-sm leading-relaxed text-slate-700">{pv.excerpt}</p> : null}
                          <div className="mt-auto pt-4">
                            {url ? (
                              <Button asChild variant="outline" size="sm">
                                <a href={url} target="_blank" rel="noopener">
                                  Open preview (PDF)
                                </a>
                              </Button>
                            ) : (
                              <p className="text-xs text-slate-500">Preview files open here once the live catalogue is connected.</p>
                            )}
                          </div>
                        </Card>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="mt-4 text-sm text-slate-600">A preview for this material is being prepared.</p>
              )}
            </section>

            {product.description ? (
              <section aria-labelledby="about" className="mt-10">
                <h2 id="about" className="sr-only">
                  About this material
                </h2>
                {/* Description HTML is sanitised server-side by the backend (allow-listed tags only). */}
                <div className="prose-content max-w-3xl" dangerouslySetInnerHTML={{ __html: product.description }} />
              </section>
            ) : null}

            {overview.intro || overview.stats?.length || overview.question_types?.length ? (
              <section aria-labelledby="exam-overview" className="mt-10">
                <h2 id="exam-overview" className="text-lg font-semibold text-navy-950">About the exam</h2>
                {overview.intro ? <p className="mt-2 max-w-3xl whitespace-pre-line text-sm leading-relaxed text-slate-700">{overview.intro}</p> : null}
                {overview.stats?.length ? (
                  <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {overview.stats.map((st) => (
                      <div key={st.label} className="rounded-lg border border-border bg-white p-3">
                        <dt className="text-xs text-slate-500">{st.label}</dt>
                        <dd className="mt-0.5 text-base font-semibold text-navy-950">{st.value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : null}
                {overview.question_types?.length ? (
                  <div className="mt-4">
                    <h3 className="text-sm font-semibold text-navy-950">Question types covered</h3>
                    <ul className="mt-2 flex flex-wrap gap-2">
                      {overview.question_types.map((q) => <li key={q}><Badge tone="navy">{q}</Badge></li>)}
                    </ul>
                  </div>
                ) : null}
              </section>
            ) : null}

            {faqs.length ? (
              <section aria-labelledby="faq" className="mt-10">
                <h2 id="faq" className="text-lg font-semibold text-navy-950">Frequently asked questions</h2>
                <div className="mt-3 divide-y divide-border rounded-lg border border-border bg-white">
                  {faqs.map((f) => (
                    <details key={f.question} className="group px-4 py-3">
                      <summary className="cursor-pointer list-none text-sm font-medium text-navy-950 marker:hidden">
                        <span className="flex items-center justify-between gap-3">{f.question}<span className="text-slate-400 transition group-open:rotate-45" aria-hidden>+</span></span>
                      </summary>
                      <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-700">{f.answer}</p>
                    </details>
                  ))}
                </div>
              </section>
            ) : null}
          </article>

          <aside aria-label="Purchase" className="lg:row-start-1 lg:col-start-2">
            <div className="lg:sticky lg:top-24 space-y-4">
              <div className="mx-auto hidden max-w-[16rem] lg:block">
                <ProductCover product={product} eager />
              </div>
              <Card className="p-5">
                <p className="text-sm text-slate-600">One-time price</p>
                <Price kobo={product.price_kobo} className="mt-0.5 block text-3xl" />
                <p className="mt-1 text-xs text-slate-500">One-time payment · no subscription</p>
                <div className="mt-5 grid gap-2">
                  {product.available === false ? (
                    <div className="rounded-lg border border-sun-300 bg-sun-50 p-3 text-center">
                      <p className="font-semibold text-navy-950">PDF coming soon</p>
                      <p className="mt-0.5 text-xs text-slate-600">This pack is being finalised. Check back shortly to buy it.</p>
                    </div>
                  ) : (
                    <AddToCartButton productId={product.id} title={product.title} size="lg" className="w-full" />
                  )}
                </div>
                <dl className="mt-6 space-y-3 border-t border-border pt-5">
                  {facts.map(({ icon: Icon, label, value }) => (
                    <div key={label} className="flex gap-3 text-sm">
                      <Icon className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden />
                      <dt className="sr-only">{label}</dt>
                      <dd className="text-slate-700">
                        <span className="font-medium text-navy-900">{label}:</span> {value}
                      </dd>
                    </div>
                  ))}
                </dl>
              </Card>
              <Card className="space-y-3 p-5 text-sm text-slate-700">
                <p className="flex gap-3">
                  <Lock className="mt-0.5 size-4 shrink-0 text-navy-700" aria-hidden />
                  Secure payment with Paystack.
                </p>
                <p className="flex gap-3">
                  <RotateCcw className="mt-0.5 size-4 shrink-0 text-navy-700" aria-hidden />
                  <span>
                    Can't download after paying? We fix it or refund you.{" "}
                    <Link href="/legal/refunds" className="font-medium text-emerald-800 underline underline-offset-4">
                      Refund policy
                    </Link>
                  </span>
                </p>
                <p className="flex gap-3">
                  <ShieldCheck className="mt-0.5 size-4 shrink-0 text-navy-700" aria-hidden />
                  Independent study material. Not affiliated with or endorsed by the institution or employer named.
                </p>
              </Card>
            </div>
          </aside>
        </div>

        {related.length ? (
          <section aria-labelledby="related" className="mt-16 border-t border-border pt-10">
            <SectionHeading id="related" title="Candidates also prepare with" />
            <div className="mt-6">
              <ProductGrid products={related} />
            </div>
          </section>
        ) : null}
      </Container>
    </>
  );
}
