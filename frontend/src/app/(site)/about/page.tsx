import {
  ArrowRight,
  BadgeCheck,
  BookOpenCheck,
  Bot,
  Building2,
  Eye,
  FileCheck2,
  GraduationCap,
  Landmark,
  LockKeyhole,
  type LucideIcon,
  Newspaper,
  ReceiptText,
  ShieldCheck,
  Stethoscope,
  Users,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { PageHeader } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Container } from "@/components/ui/primitives";
import { config } from "@/lib/config";

export const metadata: Metadata = {
  title: "About PrepZentra",
  description:
    "PrepZentra helps Nigerian candidates prepare for nursing school entrance, recruitment aptitude tests and civil service examinations with honest, carefully prepared study materials and verified opportunity updates.",
  alternates: { canonical: "/about" },
};

const OFFER: { icon: LucideIcon; title: string; body: string; href: string; cta: string }[] = [
  {
    icon: BookOpenCheck,
    title: "Examination preparation materials",
    body: "Study packs for School of Nursing entrance examinations, recruitment aptitude tests, civil service examinations and JAMB/WAEC, with practice questions, worked answers and clear explanations.",
    href: "/materials",
    cta: "Browse materials",
  },
  {
    icon: Newspaper,
    title: "The PrepZentra Blog",
    body: "Job updates, civil service openings, graduate trainee programmes, health and nursing roles, and admissions news, summarised from official announcements with eligibility, deadlines and the official application link.",
    href: "/blog",
    cta: "Read the blog",
  },
  {
    icon: Bot,
    title: "Help when you need it",
    body: "A friendly support team and an AI assistant that can check your orders and downloads, explain how the platform works and help you choose the right material for your examination.",
    href: "/contact",
    cta: "Contact support",
  },
];

const AUDIENCE: { icon: LucideIcon; title: string; body: string }[] = [
  { icon: Stethoscope, title: "Nursing school applicants", body: "Preparing for School of Nursing and Midwifery entrance examinations." },
  { icon: Building2, title: "Graduates and job seekers", body: "Facing recruitment aptitude tests and CBT screening for public and private employers." },
  { icon: Landmark, title: "Civil service candidates", body: "Preparing for federal and state civil service recruitment and promotion examinations." },
  { icon: GraduationCap, title: "Students", body: "Revising for JAMB, WAEC and other admission examinations." },
];

const STANDARDS: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: FileCheck2,
    title: "Accurate, clearly described content",
    body: "Every pack states its page count, edition and last update, and shows free sample pages, so you know exactly what you are buying. Our practice questions are prepared to reflect each examination's format; we never present them as official examination papers.",
  },
  {
    icon: BadgeCheck,
    title: "Rights we respect",
    body: "We publish only material we are entitled to distribute, and every purchased copy is licensed to its buyer.",
  },
  {
    icon: Newspaper,
    title: "Verified opportunity updates",
    body: "Recruitment and admissions posts are drawn from official sources, checked for dates and authenticity, and link to the official portal. When an opportunity closes, we mark it closed.",
  },
  {
    icon: Eye,
    title: "Honest pricing",
    body: "One clear price per pack. No fake discounts, no countdown timers and no hidden charges.",
  },
  {
    icon: Users,
    title: "Independent",
    body: "PrepZentra is not affiliated with any school, examination body, government agency or employer we write about, and we say so plainly.",
  },
  {
    icon: ReceiptText,
    title: "Accountable",
    body: "Every purchase comes with an official receipt and a full order history in your account, and our refund policy is published in plain language.",
  },
];

const TRUST: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: LockKeyhole,
    title: "Secure payments",
    body: "Payments are processed by Paystack by card, bank transfer or USSD. Your card details are never stored or seen by PrepZentra.",
  },
  {
    icon: ShieldCheck,
    title: "Your data, protected",
    body: "We collect only what we need to deliver your materials and support you, protect your account with modern security, and never sell your information.",
  },
  {
    icon: Building2,
    title: "Safe applications",
    body: "Genuine employers and schools do not ask for payment to apply or to be shortlisted. Reading our updates and applying through official links is always free.",
  },
];

export default function AboutPage() {
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "AboutPage",
    name: "About PrepZentra",
    url: `${config.siteUrl}/about`,
    about: { "@type": "Organization", name: config.siteName, url: config.siteUrl, email: config.supportEmail },
  };
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "About" }]}
        title="About PrepZentra"
        description="Helping Nigerian candidates prepare with confidence for the examinations and opportunities that shape their careers."
      />

      {/* ================================================================== mission */}
      <section aria-labelledby="mission" className="py-12 sm:py-16">
        <Container className="grid gap-10 lg:grid-cols-[1.4fr_1fr] lg:items-center">
          <div className="max-w-2xl">
            <p className="text-sm font-semibold uppercase tracking-wider text-emerald-700">Our mission</p>
            <h2 id="mission" className="mt-2 text-2xl font-bold tracking-tight text-navy-950 sm:text-3xl">
              Fair, reliable preparation for every candidate
            </h2>
            <div className="mt-5 space-y-4 text-[17px] leading-relaxed text-slate-700">
              <p>
                Every year, thousands of Nigerians sit entrance examinations, recruitment aptitude tests and civil service
                examinations that decide their next step. Too often, they prepare with outdated material, unclear offers or
                information they cannot verify.
              </p>
              <p>
                PrepZentra exists to change that. We provide carefully prepared study materials and verified opportunity
                updates in one trustworthy place, so candidates can spend their time preparing, not searching, and walk
                into the examination hall ready.
              </p>
            </div>
          </div>
          <div className="rounded-2xl border border-border bg-gradient-to-br from-navy-950 to-navy-800 p-7 text-white shadow-raised">
            <p className="text-sm font-semibold uppercase tracking-wider text-sun-300">What we stand for</p>
            <ul className="mt-5 space-y-4">
              {["Clarity before payment", "Accuracy you can verify", "Security in every transaction", "Respect for every candidate"].map((v) => (
                <li key={v} className="flex items-start gap-3">
                  <BadgeCheck className="mt-0.5 size-5 shrink-0 text-sun-300" aria-hidden />
                  <span className="font-medium">{v}</span>
                </li>
              ))}
            </ul>
          </div>
        </Container>
      </section>

      {/* ================================================================== what we offer */}
      <section aria-labelledby="offer" className="border-y border-border bg-slate-50 py-12 sm:py-16">
        <Container>
          <h2 id="offer" className="text-2xl font-bold tracking-tight text-navy-950 sm:text-3xl">What we offer</h2>
          <p className="mt-2 max-w-2xl text-slate-600">Everything a candidate needs, from the first announcement to examination day.</p>
          <ul className="mt-8 grid auto-rows-fr gap-5 md:grid-cols-3">
            {OFFER.map(({ icon: Icon, title, body, href, cta }) => (
              <li key={title} className="flex h-full flex-col rounded-xl border border-border bg-white p-6 shadow-card">
                <span className="flex size-11 items-center justify-center rounded-lg bg-emerald-50 text-emerald-800">
                  <Icon className="size-6" aria-hidden />
                </span>
                <h3 className="mt-4 text-lg font-semibold text-navy-950">{title}</h3>
                <p className="mt-2 flex-1 text-[15px] leading-relaxed text-slate-600">{body}</p>
                <Link href={href} className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-800 hover:underline underline-offset-4">
                  {cta} <ArrowRight className="size-4" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* ================================================================== who we serve */}
      <section aria-labelledby="audience" className="py-12 sm:py-16">
        <Container>
          <h2 id="audience" className="text-2xl font-bold tracking-tight text-navy-950 sm:text-3xl">Who we serve</h2>
          <ul className="mt-8 grid auto-rows-fr gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {AUDIENCE.map(({ icon: Icon, title, body }) => (
              <li key={title} className="h-full rounded-xl border border-border bg-white p-6">
                <Icon className="size-6 text-navy-800" aria-hidden />
                <h3 className="mt-3 font-semibold text-navy-950">{title}</h3>
                <p className="mt-1.5 text-[15px] leading-relaxed text-slate-600">{body}</p>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* ================================================================== standards */}
      <section aria-labelledby="standards" className="border-t border-border bg-slate-50 py-12 sm:py-16">
        <Container>
          <h2 id="standards" className="text-2xl font-bold tracking-tight text-navy-950 sm:text-3xl">Our standards</h2>
          <p className="mt-2 max-w-2xl text-slate-600">Promises we keep, and that you can check for yourself.</p>
          <ul className="mt-8 grid auto-rows-fr gap-5 md:grid-cols-2 lg:grid-cols-3">
            {STANDARDS.map(({ icon: Icon, title, body }) => (
              <li key={title} className="h-full rounded-xl border border-border bg-white p-6 shadow-card">
                <span className="flex size-10 items-center justify-center rounded-lg bg-sun-50 text-sun-800">
                  <Icon className="size-5" aria-hidden />
                </span>
                <h3 className="mt-4 font-semibold text-navy-950">{title}</h3>
                <p className="mt-1.5 text-[15px] leading-relaxed text-slate-600">{body}</p>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* ================================================================== trust */}
      <section aria-labelledby="trust" className="py-12 sm:py-16">
        <Container>
          <h2 id="trust" className="text-2xl font-bold tracking-tight text-navy-950 sm:text-3xl">Your safety and trust</h2>
          <ul className="mt-8 grid auto-rows-fr gap-5 md:grid-cols-3">
            {TRUST.map(({ icon: Icon, title, body }) => (
              <li key={title} className="flex h-full gap-4 rounded-xl border border-border bg-white p-6">
                <Icon className="size-6 shrink-0 text-emerald-700" aria-hidden />
                <div>
                  <h3 className="font-semibold text-navy-950">{title}</h3>
                  <p className="mt-1.5 text-[15px] leading-relaxed text-slate-600">{body}</p>
                </div>
              </li>
            ))}
          </ul>
        </Container>
      </section>

      {/* ================================================================== contact / CTA */}
      <section aria-labelledby="contact-us" className="pb-16">
        <Container>
          <div className="flex flex-col gap-6 rounded-2xl bg-navy-950 p-8 text-white sm:p-10 lg:flex-row lg:items-center lg:justify-between">
            <div className="max-w-xl">
              <h2 id="contact-us" className="text-2xl font-bold">We are here to help</h2>
              <p className="mt-2 text-navy-200">
                Questions about a material, a payment or an opportunity? Write to{" "}
                <a href={`mailto:${config.supportEmail}`} className="font-semibold text-sun-300 hover:underline underline-offset-4">
                  {config.supportEmail}
                </a>{" "}
                or reach us {config.supportHours}.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <Button asChild>
                <Link href="/materials">
                  Browse materials <ArrowRight />
                </Link>
              </Button>
              <Button asChild variant="outline" className="border-white/30 bg-transparent text-white hover:bg-white/10 hover:text-white">
                <Link href="/contact">Contact support</Link>
              </Button>
            </div>
          </div>
        </Container>
      </section>
    </>
  );
}
