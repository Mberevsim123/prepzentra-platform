/** Catalogue service: the only place catalogue pages get data from (the FastAPI backend). */

import { apiRequest } from "@/lib/api/client";
import type { Category, Employer, Institution, Page, Product, ProductQuery } from "@/lib/api/types";
import { config } from "@/lib/config";

const CATALOGUE_REVALIDATE = 60; // seconds: newly published materials appear within a minute

export async function listProducts(query: ProductQuery = {}): Promise<Page<Product>> {
  return apiRequest<Page<Product>>("/products", { query: { ...query }, next: { revalidate: CATALOGUE_REVALIDATE } });
}

export async function getProduct(slug: string): Promise<Product | null> {
  try {
    return await apiRequest<Product>(`/products/${encodeURIComponent(slug)}`, { next: { revalidate: CATALOGUE_REVALIDATE } });
  } catch (error) {
    if ((error as { status?: number }).status === 404) return null;
    throw error;
  }
}

export async function listCategories(): Promise<Category[]> {
  return apiRequest<Category[]>("/categories", { next: { revalidate: 300 } });
}

export async function listInstitutions(): Promise<Institution[]> {
  return apiRequest<Institution[]>("/institutions", { next: { revalidate: 300 } });
}

export async function listEmployers(): Promise<Employer[]> {
  return apiRequest<Employer[]>("/employers", { next: { revalidate: 300 } });
}

/** One free-preview page as an image (1-based). Previews are view-only: the preview PDF is never served publicly. */
export function previewPageUrl(productSlug: string, previewId: string, page: number): string {
  return `${config.apiBaseUrl}/products/${encodeURIComponent(productSlug)}/previews/${previewId}/pages/${page}`;
}

/** Cover image served by the backend (`image_url` is set only when the product has one). */
/** Cover widths the API serves as small WebP copies (the stored original is often several megabytes). */
export const COVER_WIDTHS = [240, 480, 960] as const;

/**
 * A product's cover URL. `width` asks for a resized WebP copy; the content version (?v=) from the API makes the URL
 * change whenever the cover changes, so browsers can cache it for a year.
 */
export function productImageUrl(product: Pick<Product, "slug" | "image_url">, width?: (typeof COVER_WIDTHS)[number]): string | null {
  if (!product.image_url) return null;
  if (product.image_url.startsWith("http")) return product.image_url;
  const version = new URLSearchParams(product.image_url.split("?")[1] ?? "").get("v");
  const params = new URLSearchParams();
  if (version) params.set("v", version);
  if (width) params.set("w", String(width));
  const query = params.toString();
  return `${config.apiBaseUrl}/products/${encodeURIComponent(product.slug)}/image${query ? `?${query}` : ""}`;
}

export interface PublicStats { materials: number; learners: number; studying_now: number; downloads: number }

/** Real platform figures for the homepage (refreshed every few minutes). */
export async function getPublicStats(): Promise<PublicStats> {
  return apiRequest<PublicStats>("/stats", { next: { revalidate: 120 } });
}
