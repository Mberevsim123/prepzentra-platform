/** Public runtime configuration. Only non-secret values may live in NEXT_PUBLIC_* variables. */

const env = (value: string | undefined, fallback: string) => (value && value.trim() ? value.trim() : fallback);

export const config = {
  /**
   * Where the browser calls the API. Either absolute (e.g. https://api.prepzentra.ng/api/v1) or a same-origin
   * path ("/api/v1"), in which case the website proxies to the API (src/app/api/v1/[...path]/route.ts).
   */
  apiBaseUrl: env(process.env.NEXT_PUBLIC_API_BASE_URL, "http://localhost:8000/api/v1").replace(/\/$/, ""),
  siteUrl: env(process.env.NEXT_PUBLIC_SITE_URL, "http://localhost:3000").replace(/\/$/, ""),
  siteName: "PrepZentra",
  /** Customer-support channels (placeholders until the real numbers are set in .env.local). */
  supportEmail: env(process.env.NEXT_PUBLIC_SUPPORT_EMAIL, "support@prepzentra.ng"),
  supportPhone: env(process.env.NEXT_PUBLIC_SUPPORT_PHONE, "+234 800 000 0000"),
  supportWhatsapp: env(process.env.NEXT_PUBLIC_SUPPORT_WHATSAPP, "+234 800 000 0000"),
  supportSms: env(process.env.NEXT_PUBLIC_SUPPORT_SMS, env(process.env.NEXT_PUBLIC_SUPPORT_PHONE, "+234 800 000 0000")),
  supportHours: env(process.env.NEXT_PUBLIC_SUPPORT_HOURS, "Monday–Saturday, 8am–8pm WAT"),
} as const;
