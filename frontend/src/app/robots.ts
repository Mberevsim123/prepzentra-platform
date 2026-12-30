import type { MetadataRoute } from "next";
import { config } from "@/lib/config";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/account", "/admin", "/cart", "/checkout", "/practice/subjects", "/practice/sessions", "/reset-password"] },
    sitemap: `${config.siteUrl}/sitemap.xml`,
  };
}
