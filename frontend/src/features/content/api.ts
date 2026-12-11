/** Editorial pages and site-wide search. */

import { apiRequest } from "@/lib/api/client";
import type { ContentPage, SearchResult } from "@/lib/api/types";
import { getLegalDoc } from "./legal";

/** Bundled policy text, used only until an administrator publishes the page in the CMS. */
function bundledPage(slug: string): ContentPage | null {
  const doc = getLegalDoc(slug);
  if (!doc) return null;
  const body = doc.sections.map((s) => `<h2>${s.heading}</h2>${s.body.map((p) => `<p>${p}</p>`).join("")}`).join("");
  return { id: doc.slug, slug: doc.slug, title: doc.title, body, status: "PUBLISHED", published_at: doc.updated, updated_at: doc.updated };
}

/** Published CMS page (terms, privacy, refunds…), falling back to the bundled policy text if none is published. */
export async function getPage(slug: string): Promise<ContentPage | null> {
  try {
    return await apiRequest<ContentPage>(`/pages/${encodeURIComponent(slug)}`, { next: { revalidate: 600 } });
  } catch (error) {
    // 404: no managed copy yet. 0: API unreachable (e.g. during a build) — show the bundled policy text; ISR
    // replaces it with the managed version on the next revalidation once the API answers.
    const status = (error as { status?: number }).status;
    if (status === 404 || status === 0) return bundledPage(slug);
    throw error;
  }
}

export async function search(q: string, type: "all" | "products" | "jobs" = "all", page = 1): Promise<SearchResult> {
  return apiRequest<SearchResult>("/search", { query: { q, type, page, page_size: 20 }, next: { revalidate: 60 } });
}
