import { ArrowRight, CircleCheck, ClipboardList, PenLine, TrendingUp, type LucideIcon } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Breadcrumbs, SectionHeading } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Container } from "@/components/ui/primitives";
import { listProducts } from "@/features/catalogue/api";
import { CatalogueBrowser, type SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { cn, formatNaira } from "@/lib/utils";
import { getCatalogue, listOffers } from "../api";
import { EXAMS, PLANS_PATH, type ExamSlug } from "../exams";
import { SubjectPicker } from "./subject-picker";

const STEPS: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: ClipboardList, title: "Choose a subject", body: "Pick topics, or let us mix them for you." },
  { icon: PenLine, title: "Answer and learn", body: "See the right answer and why, straight after each question." },
  { icon: TrendingUp, title: "Take a timed mock", body: "Practise at examination pace and see where to improve." },
];

export const examMetadata = (slug: ExamSlug): Metadata => ({
  title: EXAMS[slug].title,
  description: EXAMS[slug].description,
  alternates: { canonical: `/${slug}` },
});

/** One page for JAMB, WAEC and NECO: online practice first, then the PDF packs, which are sold separately. */
export async function ExamSection({ slug, searchParams }: { slug: ExamSlug; searchParams: SearchParams }) {
  const words = EXAMS[slug];
  const [catalogue, offers, packs] = await Promise.all([
    getCatalogue().catch(() => null),
    listOffers().catch(() => []),
    listProducts({ category: words.category, page_size: 1 }).then((p) => p.total, () => 0),
  ]);
  const exam = catalogue?.find((e) => e.body === words.body) ?? null;
  const open = exam?.subjects.some((s) => s.has_questions) ?? false;
  const prices = offers.filter((o) => o.examinations.some((e) => e.id === exam?.examination_id)).map((o) => o.price_kobo);
  return (
    <>
      <header className="bg-navy-950 text-white">
        <Container className="pb-8 pt-4 sm:pb-12 sm:pt-6">
          <div className="hidden sm:block [&_*]:!text-navy-200">
            <Breadcrumbs items={[{ label: "Home", href: "/" }, { label: words.label }]} />
          </div>
          <nav aria-label="Examination" className="grid grid-cols-3 gap-1 rounded-xl bg-white/10 p-1 sm:mt-5 sm:max-w-sm">
            {(Object.keys(EXAMS) as ExamSlug[]).map((s) => (
              <Link
                key={s}
                href={`/${s}`}
                aria-current={s === slug ? "page" : undefined}
                className={cn("flex h-11 items-center justify-center rounded-lg text-[15px] font-semibold", s === slug ? "bg-white text-navy-950 shadow-sm" : "text-white hover:bg-white/10")}
              >
                {EXAMS[s].label}
              </Link>
            ))}
          </nav>
          <h1 className="mt-6 max-w-2xl text-balance text-[1.75rem] font-bold leading-tight sm:text-4xl">{words.title}</h1>
          <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-navy-200 sm:text-lg">{words.description}</p>
          {open ? (
            <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">
              <Button asChild size="lg"><a href="#subjects">Choose a subject</a></Button>
              {prices.length ? (
                <Link href={`${PLANS_PATH}?exam=${words.body}`} className="flex min-h-11 items-center justify-center gap-1.5 rounded-md px-3 text-[15px] font-semibold text-white underline-offset-4 hover:underline">
                  Plans from {formatNaira(Math.min(...prices))} <ArrowRight className="size-4" aria-hidden />
                </Link>
              ) : null}
            </div>
          ) : null}
        </Container>
      </header>

      <Container className="py-7 lg:py-10">
        <SubjectPicker exam={exam} label={words.label} />

        <section aria-labelledby="how-heading" className="mt-10 rounded-2xl bg-navy-50 p-5 sm:p-8">
          <h2 id="how-heading" className="text-lg font-bold text-navy-950 sm:text-xl">How practice works</h2>
          <ol className="mt-5 grid gap-5 sm:grid-cols-3">
            {STEPS.map(({ icon: Icon, title, body }) => (
              <li key={title} className="flex gap-3.5 sm:flex-col">
                <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-white text-emerald-700 shadow-card"><Icon className="size-5" aria-hidden /></span>
                <div>
                  <h3 className="font-semibold text-navy-950">{title}</h3>
                  <p className="mt-0.5 text-sm leading-relaxed text-slate-700">{body}</p>
                </div>
              </li>
            ))}
          </ol>
          <p className="mt-6 flex items-start gap-2 text-sm text-slate-700">
            <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden />
            Practice questions are written for the syllabus and marked as practice. Real past questions always show their year.
          </p>
        </section>
      </Container>

      {packs ? (
        <section aria-labelledby="packs-heading" className="border-t border-border">
          <Container className="pt-8 lg:pt-10">
            <SectionHeading
              id="packs-heading"
              title={`${words.label} PDF packs to download`}
              description="Bought one at a time and kept in your library. Packs and practice subscriptions are separate: buying one does not include the other."
            />
          </Container>
          <CatalogueBrowser searchParams={searchParams} basePath={`/${slug}`} lockedCategory={words.category} />
        </section>
      ) : null}
    </>
  );
}

/** Same shape as the page, so nothing moves when it arrives. */
export function ExamSkeleton() {
  return (
    <div aria-busy="true">
      <span className="sr-only">Loading…</span>
      <div className="bg-navy-950">
        <Container className="pb-8 pt-4 sm:pb-12 sm:pt-6">
          <div className="h-[3.25rem] rounded-xl bg-white/10 sm:mt-10 sm:max-w-sm" />
          <div className="mt-6 h-9 w-4/5 max-w-xl animate-pulse rounded bg-white/15" />
          <div className="mt-4 h-5 w-full max-w-2xl animate-pulse rounded bg-white/10" />
          <div className="mt-2 h-5 w-2/3 max-w-lg animate-pulse rounded bg-white/10" />
          <div className="mt-6 h-12 rounded-md bg-white/10 sm:w-44" />
        </Container>
      </div>
      <Container className="grid gap-3 py-7 sm:grid-cols-2 lg:grid-cols-3">
        {[1, 2, 3, 4, 5, 6].map((i) => <div key={i} className="h-20 animate-pulse rounded-xl bg-slate-100" />)}
      </Container>
    </div>
  );
}
