import type { MetadataRoute } from "next";
import { listProducts } from "@/features/catalogue/api";
import { LEGAL_DOCS } from "@/features/content/legal";
import { listJobs } from "@/features/jobs/api";
import { config } from "@/lib/config";

export const revalidate = 3600;

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = config.siteUrl;
  // If the API is unreachable (e.g. during a build), publish the static entries; the hourly revalidation adds
  // materials and jobs once it answers.
  const empty = { items: [], total: 0, page: 1, page_size: 0 };
  const [products, jobs] = await Promise.all([
    listProducts({ page_size: 100 }).catch(() => empty),
    listJobs({ page_size: 100 }).catch(() => empty),
  ]);
  const fixed = ["", "/jamb", "/waec", "/neco", "/practice/plans", "/materials", "/nursing", "/aptitude-tests", "/blog", "/about", "/faq", "/contact"].map((p) => ({
    url: `${base}${p}`,
    changeFrequency: "daily" as const,
  }));
  return [
    ...fixed,
    ...products.items.filter((p) => !p.noindex && !p.canonical_url).map((p) => ({ url: `${base}/materials/${p.slug}`, lastModified: p.published_at ?? undefined })),
    ...jobs.items.map((j) => ({ url: `${base}/jobs/${j.slug}`, lastModified: j.published_at ?? undefined })),
    ...LEGAL_DOCS.map((d) => ({ url: `${base}/legal/${d.slug}`, lastModified: d.updated })),
  ];
}
