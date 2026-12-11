/** Catalogue service: the only place catalogue pages get data from (the FastAPI backend). */

import { apiRequest } from "@/lib/api/client";
import type { Category, Employer, Institution, Page, Product, ProductQuery } from "@/lib/api/types";
import { config } from "@/lib/config";

const CATALOGUE_REVALIDATE = 300; // seconds: published catalogue data is cacheable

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
  return apiRequest<Category[]>("/categories", { next: { revalidate: 3600 } });
}

export async function listInstitutions(): Promise<Institution[]> {
  return apiRequest<Institution[]>("/institutions", { next: { revalidate: 3600 } });
}

export async function listEmployers(): Promise<Employer[]> {
  return apiRequest<Employer[]>("/employers", { next: { revalidate: 3600 } });
}

/** Public URL of a preview PDF (served by the backend). */
export function previewFileUrl(productSlug: string, previewId: string): string {
  return `${config.apiBaseUrl}/products/${encodeURIComponent(productSlug)}/previews/${previewId}/file`;
}

/** Cover image served by the backend (`image_url` is set only when the product has one). */
export function productImageUrl(product: Pick<Product, "slug" | "image_url">): string | null {
  if (!product.image_url) return null;
  return product.image_url.startsWith("http") ? product.image_url : `${config.apiBaseUrl}/products/${encodeURIComponent(product.slug)}/image`;
}
