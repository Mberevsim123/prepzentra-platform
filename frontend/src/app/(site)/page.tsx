import {
  ArrowRight,
  Award,
  BadgeCheck,
  BrainCircuit,
  Briefcase,
  Building2,
  CheckCircle2,
  Clock,
  Download,
  Eye,
  FileCheck2,
  GraduationCap,
  NotebookPen,
  PencilRuler,
  LayoutGrid,
  Landmark,
  Library,
  LockKeyhole,
  MessageCircle,
  ReceiptText,
  School,
  Search,
  ShieldCheck,
  Stethoscope,
  type LucideIcon,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { SectionHeading } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Accordion } from "@/components/ui/overlays";
import { Container } from "@/components/ui/primitives";
import { getPublicStats, listCategories, listEmployers, listInstitutions, listProducts } from "@/features/catalogue/api";
import { ProductGrid } from "@/features/catalogue/components/product-card";
import { LogoSlider, type SlideLogo } from "@/components/shared/logo-slider";
import { EXAM_BODIES } from "@/lib/exam-bodies";
import { FAQ_ITEMS } from "@/features/content/faq";
import { listJobs } from "@/features/jobs/api";
import { JobCard } from "@/features/jobs/components/job-card";
import type { Page, Product } from "@/lib/api/types";
import { config } from "@/lib/config";
import { whatsappLink } from "@/lib/support";

export const revalidate = 60;

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: { type: "website", siteName: "PrepZentra", locale: "en_NG", url: "/",
               images: [{ url: "/opengraph-image", width: 1200, height: 630, alt: "PrepZentra — exam preparation for Nigerian candidates" }],
               title: "PrepZentra — Exam preparation materials and recruitment updates",
               description: "Aptitude tests, School of Nursing entrance, JAMB, civil service exams and scholarships: prep packs with free previews, plus free verified updates." },
};

/** Organization + WebSite (site search) + FAQPage structured data for search engines. */
function homeJsonLd(): Record<string, unknown>[] {
  const site = config.siteUrl;
  const faqs = FAQ_ITEMS.slice(0, 6).filter((f) => typeof f.a === "string");
  return [
    { "@context": "https://schema.org", "@type": "Organization", name: "PrepZentra", url: site, logo: `${site}/opengraph-image`,
      contactPoint: [{ "@type": "ContactPoint", contactType: "customer support", email: config.supportEmail,
                       telephone: config.supportPhone, areaServed: "NG", availableLanguage: "en" }] },
    { "@context": "https://schema.org", "@type": "WebSite", name: "PrepZentra", url: site,
      potentialAction: { "@type": "SearchAction", target: `${site}/search?q={search_term_string}`, "query-input": "required name=search_term_string" } },
    ...(faqs.length ? [{ "@context": "https://schema.org", "@type": "FAQPage",
      mainEntity: faqs.map((f) => ({ "@type": "Question", name: f.q, acceptedAnswer: { "@type": "Answer", text: f.a as string } })) }] : []),
  ];
}

/* -------------------------------------------------------------------------- data helpers */

const EMPTY_PAGE: Page<never> = { items: [], total: 0, page: 1, page_size: 0 };
const HOME_MATERIAL_LIMIT = 12;

/** Give each category a chance before filling the remaining places with its next newest materials. */
function selectHomeMaterials(shelves: Product[][], fallback: Product[]): Product[] {
  const selected = new Map<string, Product>();
  for (let index = 0; index < HOME_MATERIAL_LIMIT && selected.size < HOME_MATERIAL_LIMIT; index++) {
    const round = shelves.map((shelf) => shelf[index]).filter((product): product is Product => !!product)
      .sort((a, b) => Date.parse(b.updated_at ?? b.published_at ?? "") - Date.parse(a.updated_at ?? a.published_at ?? ""));
    for (const product of round) {
      if (selected.size >= HOME_MATERIAL_LIMIT) break;
      selected.set(product.id, product);
    }
  }
  for (const product of fallback) {
    if (selected.size >= HOME_MATERIAL_LIMIT) break;
    selected.set(product.id, product);
  }
  return [...selected.values()].sort((a, b) =>
    Date.parse(b.updated_at ?? b.published_at ?? "") - Date.parse(a.updated_at ?? a.published_at ?? ""));
}

/** A homepage section must never take the whole page down: failed reads render as empty. */
async function safe<T>(p: Promise<T>, fallback: T): Promise<T> {
  try {
    return await p;
  } catch {
    return fallback;
  }
}

const total = (q: Parameters<typeof listProducts>[0]) =>
  safe(listProducts({ ...q, page_size: 1 }), EMPTY_PAGE).then((r) => r.total);

/** Never advertise an empty shelf as "0 materials". */
const materialsLabel = (n: number) => (n ? `${n} material${n === 1 ? "" : "s"}` : "Explore");

const initials = (name: string) =>
  name
    .replace(/[^A-Za-z0-9 ]/g, " ")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");

/* -------------------------------------------------------------------------- static content */

const POPULAR = [
  { label: "Aptitude tests", href: "/aptitude-tests" },
  { label: "School of Nursing", href: "/nursing" },
  { label: "JAMB", href: "/jamb" },
  { label: "WAEC", href: "/waec" },
  { label: "NECO", href: "/neco" },
  { label: "Civil service", href: "/civil-service" },
  { label: "Scholarships", href: "/scholarships" },
];


/**
 * Each exam tile has its own colour, used for the top bar, the icon chip, the arrow and the hover outline. Deep,
 * muted shades so the row reads as one professional set; full class names so Tailwind keeps them.
 */
const TILE_TONES = {
  indigo: { bar: "bg-indigo-700", chip: "bg-indigo-50 text-indigo-700", arrow: "text-indigo-700", hover: "hover:border-indigo-300" },
  amber: { bar: "bg-amber-500", chip: "bg-amber-50 text-amber-700", arrow: "text-amber-700", hover: "hover:border-amber-300" },
  teal: { bar: "bg-teal-600", chip: "bg-teal-50 text-teal-700", arrow: "text-teal-700", hover: "hover:border-teal-300" },
  green: { bar: "bg-green-700", chip: "bg-green-50 text-green-800", arrow: "text-green-700", hover: "hover:border-green-300" },
  sky: { bar: "bg-sky-700", chip: "bg-sky-50 text-sky-700", arrow: "text-sky-700", hover: "hover:border-sky-300" },
  rose: { bar: "bg-rose-700", chip: "bg-rose-50 text-rose-700", arrow: "text-rose-700", hover: "hover:border-rose-300" },
} as const;

/** Stats are real; each is shown only once it is large enough to be meaningful (never a lonely "2"). */
const STAT_FLOORS = { learners: 100, studying_now: 10, downloads: 100, materials: 10 } as const;

const HERO_POINTS = ["Free preview pages on every pack", "Secure Paystack checkout", "Download from your library when ready"];

const FEATURE_STRIP: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: Eye, title: "Free previews", body: "Real sample pages before you pay" },
  { icon: FileCheck2, title: "Worked answers", body: "Explanations, not just answer keys" },
  { icon: Clock, title: "Kept current", body: "Revised for each exam cycle" },
];

const PREVIEW_POINTS: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: Eye, title: "Open sample pages", body: "Read real questions and answers from the pack, free, with no account." },
  { icon: LockKeyhole, title: "Pay once, securely", body: "Pay securely with Paystack and get an instant receipt." },
  { icon: Download, title: "Download any time", body: "Your PDF lands in your library and stays there for every device." },
];

const WHY: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: BadgeCheck, title: "One honest price", body: "No fake discounts or countdown timers. The price you see is the price you pay." },
  { icon: FileCheck2, title: "Know what you buy", body: "Every pack lists its page count, edition, last update and free preview pages." },
  { icon: ReceiptText, title: "Receipts for every order", body: "Official receipts and a full order history in your account, always." },
  { icon: Landmark, title: "Independent and clear", body: "We are not affiliated with any school or employer, and we say so plainly." },
];

const CLOSING_LINKS = [
  { label: "Aptitude test packs", href: "/aptitude-tests" },
  { label: "School of Nursing past questions", href: "/nursing" },
  { label: "JAMB practice", href: "/jamb" },
  { label: "WAEC practice", href: "/waec" },
  { label: "NECO practice", href: "/neco" },
  { label: "Latest recruitment updates", href: "/blog" },
  { label: "Browse every material", href: "/materials" },
];

/* -------------------------------------------------------------------------- page */

export default async function HomePage() {
  const [latest, jobs, categories, employers, institutions, nursingCount, aptitudeCount, jambCount, civilCount, scholarshipPosts, live] = await Promise.all([
    safe(listProducts({ sort: "-updated_at", page_size: HOME_MATERIAL_LIMIT }), EMPTY_PAGE),
    safe(listJobs({ page_size: 3 }), EMPTY_PAGE),
    safe(listCategories(), []),
    safe(listEmployers(), []),
    safe(listInstitutions(), []),
    total({ category: "school-of-nursing" }),
    total({ category: "job-aptitude-tests" }),
    total({ category: "jamb" }),
    total({ category: "civil-service" }),
    safe(listJobs({ category: "admissions-scholarships", page_size: 1 }), EMPTY_PAGE).then((r) => r.total),
    safe(getPublicStats(), null),
  ]);

  const categoryShelves = await Promise.all(categories.filter((category) => category.status === "ACTIVE").map((category) =>
    safe(listProducts({ category: category.slug, sort: "-updated_at", page_size: HOME_MATERIAL_LIMIT }), EMPTY_PAGE)
      .then((page) => page.items)));
  const homeMaterials = selectHomeMaterials(categoryShelves, latest.items);

  // Exam tiles follow the main menu order; each carries the exam bodies it prepares for as a background.
  type Tile = { href: string; label: string; icon: LucideIcon; meta: string; tone: keyof typeof TILE_TONES; bodies: SlideLogo[] };
  const updatesMeta = (n: number, none: string) => (n ? `${n} update${n === 1 ? "" : "s"}` : none);
  const tiles: Tile[] = [
    { href: "/jamb", label: "JAMB", icon: GraduationCap, meta: jambCount ? `Online practice · ${materialsLabel(jambCount)}` : "Online practice", tone: "sky", bodies: EXAM_BODIES.jamb! },
    { href: "/waec", label: "WAEC", icon: NotebookPen, meta: "Online practice", tone: "amber", bodies: EXAM_BODIES.waec! },
    { href: "/neco", label: "NECO", icon: PencilRuler, meta: "Online practice", tone: "green", bodies: [] },
    { href: "/aptitude-tests", label: "Aptitude tests", icon: BrainCircuit, meta: materialsLabel(aptitudeCount), tone: "indigo", bodies: EXAM_BODIES.aptitude! },
    { href: "/scholarships", label: "Scholarships", icon: Award, meta: updatesMeta(scholarshipPosts, "Updates posted as they open"), tone: "amber", bodies: EXAM_BODIES.scholarships! },
    { href: "/nursing", label: "School of Nursing", icon: Stethoscope, meta: materialsLabel(nursingCount), tone: "teal", bodies: EXAM_BODIES.nursing! },
    { href: "/civil-service", label: "Civil service", icon: Landmark, meta: materialsLabel(civilCount), tone: "green", bodies: EXAM_BODIES.civil! },
    { href: "/blog", label: "Recruitment updates", icon: Briefcase, meta: jobs.total ? `${jobs.total} open update${jobs.total === 1 ? "" : "s"}` : "Updates posted as they open", tone: "rose", bodies: EXAM_BODIES.updates! },
  ];

  // "Most prepared-for": employers and institutions that actually have published materials.
  const owners = [
    ...employers.slice(0, 12).map((e) => ({ kind: "employer" as const, name: e.name, slug: e.slug })),
    ...institutions.slice(0, 12).map((s) => ({ kind: "institution" as const, name: s.short_name ?? s.name, slug: s.slug })),
  ];
  const ownerCounts = await Promise.all(owners.map((o) => total({ [o.kind]: o.slug })));
  const ranked = owners
    .map((o, i) => ({ ...o, count: ownerCounts[i] ?? 0 }))
    .filter((o) => o.count > 0)
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name))
    .slice(0, 8);

  const stats = live
    ? [
        { value: live.learners, floor: STAT_FLOORS.learners, label: "Learners", sub: "Registered and preparing on PrepZentra" },
        { value: live.studying_now, floor: STAT_FLOORS.studying_now, label: "Studying right now", sub: "Active in the last 15 minutes" },
        { value: live.downloads, floor: STAT_FLOORS.downloads, label: "Downloads", sub: "Study packs downloaded by learners" },
        { value: live.materials, floor: STAT_FLOORS.materials, label: "Study materials", sub: "Published and available to order" },
      ].filter((x) => x.value >= x.floor)
    : [];

  return (
    <>
      <script
        type="application/ld+json"
        // Built from our own constants; `<` is escaped so the data can never close the tag.
        dangerouslySetInnerHTML={{ __html: JSON.stringify(homeJsonLd()).replace(/</g, "\\u003c") }}
      />
      {/* ================================================================== hero */}
      <section className="relative overflow-hidden bg-navy-950 text-white">
        {/* Decorative study scenes (Pexels licence), served by us. Phones load only one: a hidden element fetches nothing. */}
        <div aria-hidden className="pointer-events-none absolute inset-0 flex overflow-hidden">
          <div className="hidden sm:block w-1/3 bg-cover bg-center" style={{ backgroundImage: "url('/hero/scene-1.webp')" }} />
          <div className="hidden sm:block w-1/3 bg-cover bg-center" style={{ backgroundImage: "url('/hero/scene-2.webp')" }} />
          <div className="hidden w-1/3 bg-[url('/hero/scene-3.webp')] bg-cover bg-center sm:block" />
          {/* A picture, so phones find it early and larger screens download only the empty source. */}
          <picture className="w-full sm:hidden">
            <source media="(min-width: 640px)" srcSet="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" />
            <img src="/hero/scene-phone.webp" alt="" fetchPriority="high" className="size-full object-cover" />
          </picture>
          <div className="absolute inset-0 bg-[#18231c]/50 sm:hidden" />
          <div className="absolute inset-0 bg-gradient-to-r from-[#18231c]/65 via-[#18231c]/45 to-[#18231c]/25" />
        </div>
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-[radial-gradient(60rem_30rem_at_85%_-10%,rgb(21_128_61/0.08),transparent)]"
        />
        <Container className="relative grid gap-12 py-14 sm:py-20 lg:grid-cols-[1.1fr_1fr] lg:items-center">
          <div>
            <p className="inline-flex items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-3 py-1 text-sm font-semibold text-emerald-300">
              <ShieldCheck className="size-4" aria-hidden /> Exam preparation for Nigerian candidates
            </p>
            <h1 className="mt-5 text-4xl font-bold leading-[1.08] tracking-tight sm:text-5xl lg:text-[3.4rem]">
              Study smarter.
              <br />
              <span className="text-sun-300">Walk in ready.</span>
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-navy-200">
              Practise JAMB, WAEC and NECO online with every answer explained, and prepare for aptitude tests, School of
              Nursing entrance and civil service exams with packs you can check before you pay.
            </p>

            <form action="/search" role="search" className="mt-8 max-w-xl">
              <label htmlFor="hero-search" className="sr-only">
                Search by school, employer or exam
              </label>
              <div className="flex flex-col gap-2 rounded-xl bg-white p-2 shadow-raised sm:flex-row">
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute left-3 top-1/2 size-5 -translate-y-1/2 text-slate-500" aria-hidden />
                  <input
                    id="hero-search"
                    name="q"
                    type="search"
                    placeholder="School, employer or exam — e.g. LUTH, NNPC"
                    className="h-12 w-full rounded-md pl-10 pr-3 text-base text-navy-950 placeholder:text-slate-500 focus-visible:outline-emerald-700"
                  />
                </div>
                <Button type="submit" size="lg">
                  Search
                </Button>
              </div>
            </form>
            <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
              <span className="text-navy-300">Popular:</span>
              {POPULAR.map((p) => (
                <Link
                  key={p.href}
                  href={p.href}
                  className="rounded-full border border-navy-700 px-3 py-1 text-navy-100 hover:border-emerald-400/60 hover:bg-navy-900"
                >
                  {p.label}
                </Link>
              ))}
            </div>
            <ul className="mt-7 grid gap-2.5 text-[15px] text-navy-100 sm:grid-cols-1">
              {HERO_POINTS.map((t) => (
                <li key={t} className="flex items-center gap-2.5">
                  <CheckCircle2 className="size-5 shrink-0 text-emerald-400" aria-hidden /> {t}
                </li>
              ))}
            </ul>
          </div>

          <HeroVisual materials={latest.total} />
        </Container>

        {/* feature strip */}
        <div className="relative border-t border-white/10 bg-navy-975/60">
          <Container className="grid gap-6 py-6 sm:grid-cols-3">
            {FEATURE_STRIP.map(({ icon: Icon, title, body }) => (
              <div key={title} className="flex items-center gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-emerald-400/10 text-emerald-300">
                  <Icon className="size-5" aria-hidden />
                </span>
                <div>
                  <p className="font-semibold">{title}</p>
                  <p className="text-sm text-navy-300">{body}</p>
                </div>
              </div>
            ))}
          </Container>
        </div>
      </section>

      {/* ================================================================== exam tiles */}
      <section aria-labelledby="exams" className="py-14 sm:py-16">
        <Container>
          <SectionHeading
            id="exams"
            title="Prepare for the exams that decide your next step"
            description="Aptitude CBTs from SHL, Dragnet, Workforce and TestGorilla, School of Nursing entrance, civil service exams and scholarships, with online practice for JAMB, WAEC and NECO."
            action={
              <Link href="/materials" className="inline-flex items-center gap-1 text-sm font-semibold text-emerald-800 hover:underline underline-offset-4">
                View all categories <ArrowRight className="size-4" aria-hidden />
              </Link>
            }
          />
          <ul className="mt-8 grid auto-rows-fr grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-4">
            {tiles.map(({ href, label, icon: Icon, meta, tone, bodies }, i) => {
              const t = TILE_TONES[tone];
              return (
              <li key={href}>
                <Link
                  href={href}
                  className={`group flex h-full flex-col overflow-hidden rounded-xl border border-border bg-white transition hover:-translate-y-0.5 hover:shadow-raised ${t.hover}`}
                >
                  {/* The employers, schools and exam bodies this category prepares for, one logo at a time. */}
                  <span className={`block h-1.5 ${t.bar}`} aria-hidden />
                  <span aria-hidden className="block border-b border-border">
                    {bodies.length ? <LogoSlider logos={bodies} delay={i * 450} className="h-32" /> : <span className={`flex h-32 items-center justify-center text-3xl font-bold ${t.arrow}`}>{label}</span>}
                  </span>
                  <span className="flex flex-1 items-center justify-between gap-2 p-3 sm:gap-3 sm:p-4">
                    <span className={`hidden size-10 shrink-0 items-center justify-center rounded-full sm:flex ${t.chip}`} aria-hidden>
                      <Icon className="size-5" strokeWidth={1.75} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold leading-snug text-navy-950 sm:text-base">{label}</span>
                      <span className="mt-0.5 block text-xs text-slate-600 sm:text-sm">{meta}</span>
                    </span>
                    <ArrowRight className={`size-4 shrink-0 transition-transform group-hover:translate-x-0.5 ${t.arrow}`} aria-hidden />
                  </span>
                </Link>
              </li>
              );
            })}
            <li>
              <Link
                href="/materials"
                className="flex h-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-slate-300 p-4 text-center hover:border-sun-500 hover:bg-sun-50"
              >
                <LayoutGrid className="size-7 text-sun-700" aria-hidden />
                <span className="font-semibold text-navy-950">More categories</span>
                <span className="text-sm text-slate-600">Explore all materials</span>
              </Link>
            </li>
          </ul>
          <p className="mt-4 text-xs text-slate-500">
            Test publishers and exam bodies are named only to show what each pack prepares for. PrepZentra is independent and not affiliated with any of them.
          </p>
        </Container>
      </section>

      {/* ================================================================== prep packs */}
      <section aria-labelledby="latest" className="border-y border-border bg-slate-50 py-14 sm:py-16">
        <Container>
          <SectionHeading
            id="latest"
            title="Latest prep packs"
            description="Recently published and revised for the current examination cycle."
            action={
              <Button asChild variant="outline">
                <Link href="/materials">
                  Browse all <ArrowRight />
                </Link>
              </Button>
            }
          />
          <div className="mt-8">
            {homeMaterials.length ? (
              <ProductGrid products={homeMaterials} />
            ) : (
              <p className="rounded-lg border border-dashed border-slate-300 bg-white p-8 text-center text-slate-600">
                New materials are being prepared. Check back soon.
              </p>
            )}
          </div>
        </Container>
      </section>

      {/* ================================================================== preview before you pay (split) */}
      <section aria-labelledby="preview" className="py-14 sm:py-20">
        <Container className="grid gap-12 lg:grid-cols-2 lg:items-center">
          <div>
            <p className="text-sm font-semibold text-emerald-800">How it works</p>
            <h2 id="preview" className="mt-1 text-2xl font-bold text-navy-950 sm:text-3xl">
              See it before you pay for it
            </h2>
            <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-slate-600 sm:text-base">
              Every pack shows its page count, edition and real sample pages up front, so you know exactly what you are
              getting.
            </p>
            <ol className="mt-8 space-y-6">
              {PREVIEW_POINTS.map(({ icon: Icon, title, body }, i) => (
                <li key={title} className="flex gap-4">
                  <span className="relative flex size-11 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-white">
                    <Icon className="size-5" aria-hidden />
                    <span className="absolute -right-1.5 -top-1.5 flex size-5 items-center justify-center rounded-full bg-sun-400 text-[11px] font-bold text-navy-950">
                      {i + 1}
                    </span>
                  </span>
                  <div>
                    <h3 className="font-semibold text-navy-950">{title}</h3>
                    <p className="mt-1 text-[15px] leading-relaxed text-slate-600">{body}</p>
                  </div>
                </li>
              ))}
            </ol>
            <div className="mt-8 flex flex-wrap gap-3">
              <Button asChild size="lg">
                <Link href="/materials">
                  Open a free preview <ArrowRight />
                </Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link href="/register">Create free account</Link>
              </Button>
            </div>
          </div>
          <PreviewMock />
        </Container>
      </section>

      {/* ================================================================== most prepared-for */}
      {ranked.length ? (
        <section aria-labelledby="owners" className="border-t border-border bg-slate-50 py-14 sm:py-16">
          <Container>
            <SectionHeading
              id="owners"
              title="Most prepared-for schools and employers"
              description="Ranked automatically by the number of published materials."
              action={
                <Link href="/materials" className="inline-flex items-center gap-1 text-sm font-semibold text-emerald-800 hover:underline underline-offset-4">
                  Browse all <ArrowRight className="size-4" aria-hidden />
                </Link>
              }
            />
            <ul className="mt-8 grid auto-rows-fr grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-4">
              {ranked.map((o) => (
                <li key={`${o.kind}-${o.slug}`}>
                  <Link
                    href={`/materials?${o.kind}=${encodeURIComponent(o.slug)}`}
                    className="flex h-full items-center gap-3 rounded-xl border border-border bg-white p-4 hover:shadow-raised"
                  >
                    <span
                      className={`flex size-11 shrink-0 items-center justify-center rounded-lg text-sm font-bold text-white ${
                        o.kind === "institution" ? "bg-emerald-800" : "bg-navy-800"
                      }`}
                      aria-hidden
                    >
                      {initials(o.name) || (o.kind === "institution" ? <School className="size-5" /> : <Building2 className="size-5" />)}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate font-semibold text-navy-950">{o.name}</span>
                      <span className="block text-sm text-slate-600">
                        {o.count} prep pack{o.count === 1 ? "" : "s"}
                      </span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </Container>
        </section>
      ) : null}

      {/* ================================================================== live numbers */}
      {stats.length ? (
      <section aria-labelledby="numbers" className="bg-navy-950 py-12 text-white">
        <Container>
          <h2 id="numbers" className="text-sm font-semibold uppercase tracking-wider text-emerald-300">
            Live on PrepZentra
          </h2>
          <dl className={`mt-6 grid grid-cols-2 gap-x-6 gap-y-8 ${stats.length > 2 ? "lg:grid-cols-4" : ""}`}>
            {stats.map((s) => (
              <div key={s.label} className="flex flex-col border-l-2 border-emerald-500/60 pl-4">
                <dt className="text-sm font-semibold text-navy-100">{s.label}</dt>
                <dd className="order-first text-3xl font-bold tabular-nums sm:text-4xl">{s.value.toLocaleString("en-NG")}</dd>
                <dd className="mt-1 text-sm text-navy-300">{s.sub}</dd>
              </div>
            ))}
          </dl>
        </Container>
      </section>
      ) : null}

      {/* ================================================================== why choose */}
      <section aria-labelledby="why" className="py-14 sm:py-16">
        <Container>
          <SectionHeading id="why" title="Why candidates choose PrepZentra" description="Simple promises we can keep — and you can check." />
          <ul className="mt-8 grid auto-rows-fr gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {WHY.map(({ icon: Icon, title, body }) => (
              <li key={title} className="h-full rounded-xl border border-border bg-white p-6 shadow-card">
                <span className="flex size-11 items-center justify-center rounded-lg bg-emerald-50 text-emerald-800">
                  <Icon className="size-6" aria-hidden />
                </span>
                <h3 className="mt-4 font-semibold text-navy-950">{title}</h3>
                <p className="mt-1.5 text-[15px] leading-relaxed text-slate-600">{body}</p>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* ================================================================== jobs */}
      {jobs.items.length ? (
        <section aria-labelledby="jobs" className="border-t border-border bg-slate-50 py-14 sm:py-16">
          <Container>
            <SectionHeading
              id="jobs"
              title="Latest recruitment updates"
              description="Free to read. We link to official portals — applying for a job is always free."
              action={
                <Button asChild variant="outline">
                  <Link href="/blog">
                    Visit the blog <ArrowRight />
                  </Link>
                </Button>
              }
            />
            <ul className="mt-8 grid auto-rows-fr gap-5 md:grid-cols-3">
              {jobs.items.map((job) => (
                <li key={job.id} className="flex">
                  <JobCard job={job} />
                </li>
              ))}
            </ul>
          </Container>
        </section>
      ) : null}

      {/* ================================================================== faq */}
      <section aria-labelledby="faq" className="border-t border-border py-14 sm:py-16">
        <Container className="grid gap-10 lg:grid-cols-[1fr_1.6fr]">
          <div>
            <SectionHeading id="faq" title="Questions candidates ask" description="Quick answers about packs, payment and downloads." />
            <p className="mt-4 text-[15px] text-slate-600">
              Still stuck?{" "}
              <Link href="/contact" className="font-semibold text-emerald-800 underline underline-offset-4">
                Contact us
              </Link>{" "}
              or{" "}
              <a href={whatsappLink()} target="_blank" rel="noopener noreferrer" className="font-semibold text-emerald-800 underline underline-offset-4">
                chat on WhatsApp
              </a>
              .
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              <Button asChild variant="navy">
                <Link href="/faq">Read all FAQs</Link>
              </Button>
              <Button asChild variant="outline">
                <a href={whatsappLink()} target="_blank" rel="noopener noreferrer">
                  <MessageCircle /> WhatsApp
                </a>
              </Button>
            </div>
          </div>
          <Accordion items={FAQ_ITEMS.slice(0, 6)} />
        </Container>
      </section>

      {/* ================================================================== closing CTA */}
      <section aria-labelledby="start" className="pb-16">
        <Container>
          <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-navy-900 to-navy-950 p-8 text-white sm:p-12">
            <div aria-hidden className="pointer-events-none absolute -right-20 -top-20 size-72 rounded-full bg-sun-400/15 blur-3xl" />
            <div className="relative grid gap-8 lg:grid-cols-[1.3fr_1fr] lg:items-center">
              <div>
                <h2 id="start" className="text-2xl font-bold sm:text-3xl">
                  Start preparing for your exam today
                </h2>
                <p className="mt-3 max-w-xl text-navy-200">
                  Create a free account to keep your purchases, receipts and downloads in one library.
                </p>
                <div className="mt-6 flex flex-wrap gap-3">
                  <Button asChild size="lg">
                    <Link href="/register">Create free account</Link>
                  </Button>
                  <Button asChild size="lg" variant="outline" className="border-navy-600 bg-transparent text-white hover:bg-navy-800 hover:text-white">
                    <Link href="/materials">Browse materials</Link>
                  </Button>
                </div>
              </div>
              <ul className="space-y-1">
                {CLOSING_LINKS.map((l) => (
                  <li key={l.href}>
                    <Link
                      href={l.href}
                      className="group flex items-center justify-between rounded-lg border border-white/10 px-4 py-3 font-medium hover:border-emerald-400/50 hover:bg-white/5"
                    >
                      {l.label}
                      <ArrowRight className="size-4 text-emerald-300 transition-transform group-hover:translate-x-0.5" aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </Container>
      </section>
    </>
  );
}

/* -------------------------------------------------------------------------- illustrations (built from UI, no stock imagery) */

function HeroVisual({ materials }: { materials: number }) {
  return (
    <div className="relative mx-auto hidden w-full max-w-md lg:block" aria-hidden>
      {/* back card */}
      <div className="absolute -right-2 top-6 h-[22rem] w-[17rem] rotate-6 rounded-2xl bg-emerald-900 p-5 shadow-2xl">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-white/70">
          <School className="size-4" /> Nursing entrance
        </div>
        <p className="mt-24 text-xl font-bold">School of Nursing</p>
        <p className="text-sm text-white/60">Current edition</p>
      </div>
      {/* front card */}
      <div className="relative ml-2 h-[24rem] w-[18rem] -rotate-3 rounded-2xl bg-white p-5 text-navy-950 shadow-2xl">
        <div className="flex h-32 flex-col justify-between rounded-lg bg-navy-900 p-4 text-white">
          <span className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-white/70">
            <Building2 className="size-4" /> Aptitude test
          </span>
          <span className="text-lg font-bold">Recruitment CBT</span>
        </div>
        <div className="mt-4 space-y-2">
          <div className="h-2.5 w-11/12 rounded bg-slate-200" />
          <div className="h-2.5 w-4/5 rounded bg-slate-200" />
          <div className="h-2.5 w-2/3 rounded bg-slate-200" />
        </div>
        <div className="mt-5 space-y-2">
          {["A", "B", "C"].map((o, i) => (
            <div key={o} className={`flex items-center gap-2 rounded-md border px-2.5 py-2 text-xs ${i === 1 ? "border-emerald-600 bg-emerald-50" : "border-slate-200"}`}>
              <span className={`flex size-5 items-center justify-center rounded-full text-[10px] font-bold ${i === 1 ? "bg-emerald-700 text-white" : "bg-slate-100"}`}>{o}</span>
              <span className={`h-2 rounded ${i === 1 ? "w-24 bg-emerald-200" : "w-20 bg-slate-200"}`} />
              {i === 1 ? <CheckCircle2 className="ml-auto size-4 text-emerald-700" /> : null}
            </div>
          ))}
        </div>
      </div>
      {/* floating chips */}
      <Chip className="-left-10 top-10" icon={Eye} title="Free preview" sub="Sample pages, no account" />
      <Chip className="-right-6 top-[13rem]" icon={Download} title="Library delivery" sub="PDF when ready" />
      <Chip className="-left-4 bottom-[-1.5rem]" icon={Library} title={materials ? `${materials} materials` : "New packs"} sub="Across every exam" />
    </div>
  );
}

function Chip({ className, icon: Icon, title, sub }: { className: string; icon: LucideIcon; title: string; sub: string }) {
  return (
    <div className={`absolute flex items-center gap-3 rounded-xl bg-white px-4 py-3 text-navy-950 shadow-raised ring-1 ring-black/5 ${className}`}>
      <span className="flex size-9 items-center justify-center rounded-lg bg-emerald-50 text-emerald-800">
        <Icon className="size-5" />
      </span>
      <span>
        <span className="block text-sm font-semibold">{title}</span>
        <span className="block text-xs text-slate-600">{sub}</span>
      </span>
    </div>
  );
}

function PreviewMock() {
  return (
    <figure className="relative">
      <div className="overflow-hidden rounded-2xl border border-border bg-white shadow-raised" aria-hidden>
        <div className="flex items-center gap-1.5 border-b border-border bg-slate-50 px-4 py-3">
          <span className="size-2.5 rounded-full bg-slate-300" />
          <span className="size-2.5 rounded-full bg-slate-300" />
          <span className="size-2.5 rounded-full bg-slate-300" />
          <span className="ml-3 h-5 flex-1 rounded bg-white ring-1 ring-slate-200" />
        </div>
        <div className="grid gap-5 p-5 sm:grid-cols-[10rem_1fr]">
          <div className="flex aspect-[3/4] flex-col justify-between rounded-lg bg-navy-900 p-3 text-white">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-white/70">Aptitude</span>
            <span className="text-sm font-bold leading-tight">Recruitment CBT past questions</span>
          </div>
          <div>
            <div className="flex flex-wrap gap-1.5">
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">Recently updated</span>
              <span className="rounded-full bg-navy-50 px-2 py-0.5 text-[11px] font-semibold text-navy-800">Free preview</span>
            </div>
            <div className="mt-3 h-3 w-4/5 rounded bg-slate-300" />
            <div className="mt-2 h-2.5 w-3/5 rounded bg-slate-200" />
            <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
              {[
                ["Pages", "120"],
                ["Edition", "2026"],
                ["Preview", "6 pp"],
              ].map(([k, v]) => (
                <div key={k} className="rounded-md bg-slate-50 p-2">
                  <dt className="text-[10px] text-slate-500">{k}</dt>
                  <dd className="text-sm font-bold text-navy-950">{v}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-4 flex items-center justify-between">
              <span className="h-4 w-16 rounded bg-navy-900/80" />
              <span className="rounded-md bg-sun-400 px-3 py-1.5 text-xs font-semibold text-navy-950">Add to cart</span>
            </div>
          </div>
        </div>
        <div className="border-t border-border bg-slate-50 p-5">
          <p className="text-xs font-semibold text-slate-500">PREVIEW · PAGE 3</p>
          <div className="mt-2 space-y-1.5">
            <div className="h-2 w-full rounded bg-slate-200" />
            <div className="h-2 w-11/12 rounded bg-slate-200" />
            <div className="h-2 w-3/4 rounded bg-slate-200" />
          </div>
        </div>
      </div>
      <figcaption className="mt-3 text-center text-sm text-slate-500">Every material page shows these details before checkout.</figcaption>
    </figure>
  );
}
