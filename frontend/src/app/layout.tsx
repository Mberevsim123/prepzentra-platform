import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";
import localFont from "next/font/local";
import type * as React from "react";
import { config } from "@/lib/config";
import "./globals.css";
import { Providers } from "./providers";

/** Inter's "₦" alone (2 KB). Without it, one price on a page downloads the 83 KB extended-Latin file. */
const naira = localFont({
  src: "./fonts/inter-naira.woff2", weight: "100 900", variable: "--font-naira", display: "swap", preload: false, adjustFontFallback: false,
  declarations: [{ prop: "unicode-range", value: "U+20A6" }],
});
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export const metadata: Metadata = {
  metadataBase: new URL(config.siteUrl),
  title: {
    default: "PrepZentra — Exam preparation materials and recruitment updates",
    template: "%s · PrepZentra",
  },
  description:
    "Verified School of Nursing entrance and job aptitude-test preparation materials with free previews, plus free recruitment updates for Nigerian candidates.",
  applicationName: "PrepZentra",
  openGraph: { type: "website", siteName: "PrepZentra", locale: "en_NG" },
  twitter: { card: "summary_large_image" },
  robots: { index: true, follow: true },
};

export const viewport: Viewport = {
  themeColor: "#0f1f3a",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-NG" className={`${inter.variable} ${naira.variable}`}>
      <body className="flex min-h-dvh flex-col">
        <a
          href="#main"
          className="sr-only z-[100] rounded-md bg-navy-900 px-4 py-2 text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
        >
          Skip to main content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
