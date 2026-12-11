/**
 * Fallback policy text, shown only until an administrator publishes the page under Admin > Pages (GET /pages/{slug}).
 * Final wording must be reviewed by counsel before launch.
 */

export interface LegalDoc {
  slug: string;
  title: string;
  summary: string;
  updated: string;
  sections: { heading: string; body: string[] }[];
}

export const LEGAL_DOCS: LegalDoc[] = [
  {
    slug: "terms",
    title: "Terms of use",
    summary: "The rules for using PrepZentra and the study materials you buy.",
    updated: "2026-12-01",
    sections: [
      {
        heading: "About PrepZentra",
        body: [
          "PrepZentra is an independent publisher of examination preparation materials. We are not affiliated with, endorsed by or acting for any school, examining body or employer named on the site.",
          "Recruitment updates are summaries of public advertisements. Always confirm details on the employer's official channels before applying.",
        ],
      },
      {
        heading: "Your licence",
        body: [
          "When you buy a pack, you receive a personal, non-transferable licence to download and use it for your own study.",
          "Files are watermarked to your account. Sharing, reselling or publishing them is not permitted and may lead to account suspension.",
        ],
      },
      {
        heading: "Your account",
        body: [
          "Keep your password private. You are responsible for activity on your account.",
          "We may suspend accounts that abuse the service, for example by sharing materials or attempting fraudulent payments.",
        ],
      },
    ],
  },
  {
    slug: "privacy",
    title: "Privacy policy",
    summary: "What personal data we collect, why, and the rights you have under the Nigeria Data Protection Act 2023.",
    updated: "2026-12-01",
    sections: [
      {
        heading: "What we collect",
        body: [
          "Account details you give us (name, email, and optionally phone, region and state), your orders, and download history.",
          "Payments are processed by Paystack. We receive the payment outcome and reference, never your card number, PIN or OTP.",
        ],
      },
      {
        heading: "Why we use it",
        body: [
          "To deliver purchased materials, issue receipts, prevent fraud and answer support requests.",
          "Optional region and state help us prioritise relevant content. We do not sell personal data.",
        ],
      },
      {
        heading: "Your rights",
        body: [
          "You can request a copy of your data, correction or deletion at any time through Contact support (choose “My personal data”).",
        ],
      },
    ],
  },
  {
    slug: "refunds",
    title: "Refund policy",
    summary: "When we refund a purchase and how to ask.",
    updated: "2026-12-01",
    sections: [
      {
        heading: "Duplicate or failed deliveries",
        body: [
          "If you were charged more than once for the same order, or your material could not be delivered, we refund the affected amount in full to the original payment method.",
        ],
      },
      {
        heading: "Downloaded materials",
        body: [
          "Because digital materials can be copied once downloaded, we cannot normally refund a pack after it has been downloaded. Use the free preview to check a pack before you buy.",
        ],
      },
      {
        heading: "How to request a refund",
        body: [
          "Contact support with your order reference. Approved refunds are processed through Paystack; your bank may take several working days to show the credit.",
        ],
      },
    ],
  },
];

export const getLegalDoc = (slug: string) => LEGAL_DOCS.find((d) => d.slug === slug) ?? null;
