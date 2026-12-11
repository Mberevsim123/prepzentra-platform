import { Building2, CalendarClock, ExternalLink, MapPin, ShieldAlert, Timer } from "lucide-react";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Breadcrumbs, SectionHeading } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert, Card, Container } from "@/components/ui/primitives";
import { listProducts } from "@/features/catalogue/api";
import { ProductGrid } from "@/features/catalogue/components/product-card";
import { getJob } from "@/features/jobs/api";
import { DeadlineBadge } from "@/features/jobs/components/job-card";
import { config } from "@/lib/config";
import { stateName } from "@/lib/nigeria";
import { employmentLabel, formatDate } from "@/lib/utils";

type Props = { params: Promise<{ slug: string }> };

/**
 * Incremental static regeneration: each job page is rendered on its first visit, then served from the cache
 * for everyone and refreshed in the background at most every 5 minutes (no per-request rendering under load).
 */
export const revalidate = 300;

export async function generateStaticParams(): Promise<{ slug: string }[]> {
  return []; // nothing at build time; pages are generated on demand and cached
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const job = await getJob((await params).slug);
  if (!job) return { title: "Job update not found" };
  const title = `${job.title}${job.employer ? ` — ${job.employer.name}` : ""}`;
  return { title, description: job.summary ?? undefined, alternates: { canonical: `/jobs/${job.slug}` } };
}

export default async function JobPage({ params }: Props) {
  const job = await getJob((await params).slug);
  if (!job) notFound();
  const prep = job.employer ? (await listProducts({ employer: job.employer.slug, page_size: 4 })).items : [];

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    title: job.title,
    description: job.summary ?? job.title,
    datePosted: job.published_at,
    validThrough: job.application_deadline,
    employmentType: job.employment_type ?? undefined,
    hiringOrganization: job.employer ? { "@type": "Organization", name: job.employer.name } : undefined,
    jobLocation: job.location ? { "@type": "Place", address: { "@type": "PostalAddress", addressLocality: job.location, addressCountry: "NG" } } : undefined,
    url: `${config.siteUrl}/jobs/${job.slug}`,
  };

  const facts = [
    { icon: Building2, label: "Employer", value: job.employer?.name ?? "Public employer" },
    { icon: MapPin, label: "Location", value: [job.location, stateName(job.state)].filter(Boolean).join(", ") || "Nationwide" },
    { icon: Timer, label: "Type", value: employmentLabel(job.employment_type) ?? "—" },
    { icon: CalendarClock, label: "Deadline", value: job.application_deadline ? formatDate(job.application_deadline) : "Rolling" },
  ];

  return (
    <>
      {!job.is_expired ? (
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      ) : null}
      <Container className="py-6 lg:py-8">
        <Breadcrumbs items={[{ label: "Home", href: "/" }, { label: "Blog", href: "/blog" }, { label: job.title }]} />
        <div className="mt-6 grid gap-10 lg:grid-cols-[1fr_20rem]">
          <article className="min-w-0">
            <div className="flex flex-wrap gap-2">
              <DeadlineBadge job={job} />
            </div>
            <h1 className="mt-3 text-2xl font-bold leading-tight text-navy-950 sm:text-3xl">{job.title}</h1>
            <p className="mt-2 text-base text-slate-600">
              {job.employer?.name ?? "Public employer"} · Posted {formatDate(job.published_at)}
            </p>
            {job.is_expired ? (
              <Alert tone="warning" className="mt-6" title="Applications for this opening have closed">
                We keep closed updates for reference. Browse current openings for live opportunities.
              </Alert>
            ) : null}
            {job.summary ? <p className="mt-6 text-base leading-relaxed text-slate-700">{job.summary}</p> : null}
            {job.description ? <div className="prose-content mt-2" dangerouslySetInnerHTML={{ __html: job.description }} /> : null}
            {job.eligibility ? (
              <section aria-labelledby="eligibility" className="mt-8">
                <h2 id="eligibility" className="text-lg font-semibold text-navy-950">
                  Eligibility
                </h2>
                <p className="mt-2 leading-relaxed text-slate-700">{job.eligibility}</p>
              </section>
            ) : null}
            {job.application_instructions ? (
              <section aria-labelledby="apply" className="mt-8">
                <h2 id="apply" className="text-lg font-semibold text-navy-950">
                  How to apply
                </h2>
                <p className="mt-2 leading-relaxed text-slate-700">{job.application_instructions}</p>
              </section>
            ) : null}
          </article>

          <aside aria-label="Application" className="lg:row-start-1 lg:col-start-2">
            <div className="space-y-4 lg:sticky lg:top-24">
              <Card className="p-5">
                <dl className="space-y-3">
                  {facts.map(({ icon: Icon, label, value }) => (
                    <div key={label} className="flex gap-3 text-sm">
                      <Icon className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden />
                      <div>
                        <dt className="font-medium text-navy-900">{label}</dt>
                        <dd className="text-slate-700">{value}</dd>
                      </div>
                    </div>
                  ))}
                </dl>
                {job.external_application_url && !job.is_expired ? (
                  <Button asChild size="lg" className="mt-5 w-full">
                    <a href={job.external_application_url} target="_blank" rel="noopener noreferrer nofollow">
                      Apply on official portal <ExternalLink />
                    </a>
                  </Button>
                ) : null}
              </Card>
              <Alert tone="warning" icon={<ShieldAlert aria-hidden />} title="Applying is free">
                Never pay anyone to apply, to be shortlisted or to “secure” a slot. Report suspicious requests to support.
              </Alert>
            </div>
          </aside>
        </div>

        {prep.length ? (
          <section aria-labelledby="prep" className="mt-16 border-t border-border pt-10">
            <SectionHeading id="prep" title={`Prepare for the ${job.employer?.name} assessment`} description="Optional study packs for the aptitude stage." />
            <div className="mt-6">
              <ProductGrid products={prep} />
            </div>
          </section>
        ) : null}
      </Container>
    </>
  );
}
