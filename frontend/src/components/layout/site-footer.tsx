import { Lock, Mail, MessageCircle, Phone } from "lucide-react";
import Link from "next/link";
import { Logo } from "@/components/shared";
import { Container } from "@/components/ui/primitives";
import { config } from "@/lib/config";
import { phoneLink, whatsappLink } from "@/lib/support";

const COLUMNS = [
  {
    title: "Examinations",
    links: [
      { href: "/jamb", label: "JAMB" },
      { href: "/waec", label: "WAEC" },
      { href: "/neco", label: "NECO" },
      { href: "/practice/plans", label: "Practice plans" },
    ],
  },
  {
    title: "Materials",
    links: [
      { href: "/nursing", label: "School of Nursing" },
      { href: "/aptitude-tests", label: "Job aptitude tests" },
      { href: "/materials?category=civil-service", label: "Civil service exams" },
      { href: "/materials", label: "All materials" },
    ],
  },
  {
    title: "Blog",
    links: [
      { href: "/blog", label: "All posts" },
      { href: "/blog?category=job-updates", label: "Job updates" },
      { href: "/blog?category=civil-service", label: "Civil service" },
      { href: "/blog?category=graduate-trainee", label: "Graduate trainee" },
      { href: "/blog?category=health-nursing", label: "Health & nursing" },
    ],
  },
  {
    title: "Company & help",
    links: [
      { href: "/about", label: "About PrepZentra" },
      { href: "/faq", label: "FAQ" },
      { href: "/contact", label: "Contact support" },
      { href: "/account/orders", label: "Track an order" },
    ],
  },
  {
    title: "Policies",
    links: [
      { href: "/legal/terms", label: "Terms of use" },
      { href: "/legal/privacy", label: "Privacy policy" },
      { href: "/legal/refunds", label: "Refund policy" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="site-chrome mt-auto border-t border-[#176445] bg-[#0c4933] text-navy-200">
      <Container className="py-12">
        <div className="grid gap-10 lg:grid-cols-[1.3fr_2fr]">
          <div className="max-w-sm">
            <Logo inverted />
            <p className="mt-4 text-sm leading-relaxed text-navy-200">
              Verified examination preparation materials and recruitment updates for Nigerian candidates — clear prices,
              free previews and delivery to your library when ready.
            </p>
            <ul className="mt-5 space-y-2 text-sm">
              <li className="flex items-center gap-2">
                <Mail className="size-4 text-emerald-300" aria-hidden />
                <a href={`mailto:${config.supportEmail}`} className="hover:text-white">
                  {config.supportEmail}
                </a>
              </li>
              <li className="flex items-center gap-2">
                <Phone className="size-4 text-emerald-300" aria-hidden />
                <a href={phoneLink()} className="hover:text-white">
                  {config.supportPhone}
                </a>
              </li>
              <li className="flex items-center gap-2">
                <MessageCircle className="size-4 text-emerald-300" aria-hidden />
                <a href={whatsappLink()} target="_blank" rel="noopener noreferrer" className="hover:text-white">
                  WhatsApp support ({config.supportWhatsapp})
                </a>
              </li>
            </ul>
          </div>
          <div className="grid grid-cols-2 gap-8 sm:grid-cols-3 lg:grid-cols-5">
            {COLUMNS.map((col) => (
              <nav key={col.title} aria-label={col.title}>
                <h2 className="text-sm font-semibold text-white">{col.title}</h2>
                <ul className="mt-3 space-y-2.5 text-sm">
                  {col.links.map((l) => (
                    <li key={l.href}>
                      <Link href={l.href} className="hover:text-white hover:underline underline-offset-4">
                        {l.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </nav>
            ))}
          </div>
        </div>

        <div className="mt-10 border-t border-navy-800 pt-6 text-xs leading-relaxed text-navy-300">
          <p className="flex items-start gap-2">
            <Lock className="mt-0.5 size-3.5 shrink-0 text-emerald-300" aria-hidden />
            Payments are processed securely by Paystack. PrepZentra never sees or stores your card details.
          </p>
          <p className="mt-3">
            PrepZentra is an independent study-resource publisher. We are not affiliated with, endorsed by or acting for
            any school, employer or government agency named on this site. Recruitment updates link to official sources;
            applying for a job is always free.
          </p>
          <div className="mt-6 flex flex-col gap-3 border-t border-navy-800 pt-5 sm:flex-row sm:items-center sm:justify-between">
            <p>© {new Date().getFullYear()} PrepZentra. All rights reserved.</p>
            <p className="flex items-center gap-2">
              <span>Payments secured by</span>
              <span className="rounded border border-navy-700 bg-navy-900 px-2 py-1 text-[11px] font-semibold text-navy-100">Paystack</span>
            </p>
          </div>
        </div>
      </Container>
    </footer>
  );
}
