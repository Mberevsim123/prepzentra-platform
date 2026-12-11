import { ShieldCheck } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/shared";
import { SupportChannels } from "@/components/shared/support-channels";
import { Card, Container, Skeleton } from "@/components/ui/primitives";
import { SupportForm } from "@/features/content/support-form";

export const metadata: Metadata = {
  title: "Contact support",
  description: "Get help with payments, downloads or your PrepZentra account.",
  alternates: { canonical: "/contact" },
};

export default function ContactPage() {
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Home", href: "/" }, { label: "Contact" }]}
        title="Contact support"
        description="Questions about a payment, a download or your account? We're here to help."
      />
      <Container className="grid gap-8 py-8 lg:grid-cols-[1fr_22rem] lg:py-10">
        <Suspense fallback={<Skeleton className="h-96 w-full" />}>
          <SupportForm />
        </Suspense>
        <aside className="space-y-4">
          <Card className="p-5">
            <h2 className="text-base font-semibold text-navy-950">Other ways to reach us</h2>
            <div className="mt-4">
              <SupportChannels />
            </div>
          </Card>
          <Card className="p-5">
            <ShieldCheck className="size-5 text-emerald-700" aria-hidden />
            <h2 className="mt-2 text-base font-semibold text-navy-950">We will never ask for</h2>
            <p className="mt-1 text-sm leading-relaxed text-slate-700">
              Your card PIN, OTP or password, or a bank transfer to a personal account. All payments happen on Paystack's
              checkout.
            </p>
          </Card>
          <p className="text-sm text-slate-600">
            Quick answers are in the{" "}
            <Link href="/faq" className="font-medium text-emerald-800 underline underline-offset-4">
              FAQ
            </Link>
            .
          </p>
        </aside>
      </Container>
    </>
  );
}
