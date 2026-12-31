import Link from "next/link";
import type * as React from "react";

export const FAQ_ITEMS: { q: string; a: React.ReactNode; group: "Buying" | "Access" | "Payments" | "Account" }[] = [
  {
    group: "Buying",
    q: "How do I know a pack is right for my exam?",
    a: "Each pack states the school or employer it covers, its edition, page count and the date it was last updated. Open the free preview pages to see the question style and answer explanations before you pay.",
  },
  {
    group: "Buying",
    q: "Does a practice subscription include the PDF packs?",
    a: "No. They are separate. A subscription opens online practice for the examinations in your plan until it ends. A PDF pack is bought once and stays in your library. Buying one does not include the other.",
  },
  {
    group: "Buying",
    q: "Are the online practice questions real past questions?",
    a: "Each question says what it is. A past question shows its year. Practice questions are written by us, often with the help of AI, and are marked as practice questions; they are not official examination questions.",
  },
  {
    group: "Payments",
    q: "Will my practice subscription renew by itself?",
    a: "No. You pay once for each period and we never charge your card automatically. If you renew before the current period ends, the new one starts when it ends, so you lose no days.",
  },
  {
    group: "Access",
    q: "How quickly do I receive my material after paying?",
    a: "As soon as Paystack confirms your payment, the pack appears in your library — usually within a minute. You also get a receipt by email. If a transfer takes longer to confirm, your order shows as pending and updates automatically.",
  },
  {
    group: "Payments",
    q: "Which payment methods can I use?",
    a: "We accept payment through Paystack only. Payments are processed securely by Paystack, and PrepZentra never sees or stores your payment details.",
  },
  {
    group: "Payments",
    q: "I was debited but my order still says pending. What should I do?",
    a: (
      <>
        Don't pay again. Some Paystack payments take a few minutes to confirm, and we re-check every pending payment with
        Paystack automatically. If it is still pending after 30 minutes, <Link href="/contact" className="font-medium text-emerald-800 underline underline-offset-4">contact support</Link> with your order reference.
      </>
    ),
  },
  {
    group: "Access",
    q: "How many times can I download a material?",
    a: "Each purchase includes up to five downloads, so you can save it on your phone and laptop. Each copy is personalised to your account. If you need more downloads, support can add them.",
  },
  {
    group: "Buying",
    q: "Are you affiliated with the schools and employers you mention?",
    a: "No. PrepZentra is an independent publisher of study materials. We name schools and employers only to describe which examination a pack prepares you for.",
  },
  {
    group: "Payments",
    q: "Can I get a refund?",
    a: (
      <>
        If you can't access a material you paid for, or you were charged twice, we fix it or refund you. See the{" "}
        <Link href="/legal/refunds" className="font-medium text-emerald-800 underline underline-offset-4">refund policy</Link> for details.
      </>
    ),
  },
  {
    group: "Account",
    q: "Do I need an account to buy?",
    a: "Yes — your library, receipts and download history are kept in your account so you never lose access. Registration takes a minute, and you only need an email address.",
  },
];
