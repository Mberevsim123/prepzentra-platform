/**
 * HTTP client for the FastAPI backend.
 *
 * - Browser sessions use the HttpOnly session cookie (credentials: "include"); state-changing requests carry the
 *   CSRF token the backend issued. No token or secret is ever stored in localStorage.
 * - Errors are normalised into `ApiError` (stable `code` from the backend's error envelope + correlation id for
 *   support), so UI code never parses raw responses.
 * - Financial calls pass an explicit `idempotencyKey`; see `lib/idempotency.ts` for how keys survive retries.
 */

import type { ApiErrorBody } from "./types";
import { config } from "@/lib/config";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly correlationId?: string,
    readonly details?: unknown,
    readonly retryAfterSeconds?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }

  /** The request may or may not have been applied (timeouts, 5xx): retry with the SAME idempotency key. */
  get outcomeUnknown(): boolean {
    return this.status === 0 || this.status >= 500 || this.code === "IDEMPOTENCY_IN_PROGRESS";
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

type Query = Record<string, string | number | boolean | undefined | null>;

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  query?: Query;
  body?: unknown;
  /** Multipart upload (files). The browser sets the boundary header itself. */
  form?: FormData;
  idempotencyKey?: string;
  signal?: AbortSignal;
  /** Next.js fetch cache hints for server components (e.g. { revalidate: 300 }). */
  next?: { revalidate?: number | false; tags?: string[] };
  /** "blob" for file downloads (e.g. the PDF stream from /downloads/redeem). */
  responseType?: "json" | "blob";
}

/**
 * Base URL for API calls. In the browser a relative base ("/api/v1") resolves against the page's own origin.
 * On the server (server components, sitemap) there is no page origin, so the server calls the API directly at
 * API_INTERNAL_URL (a runtime, server-only variable, e.g. the platform's private-network address) when it is set.
 */
function apiBase(): string {
  if (typeof window !== "undefined") return new URL(config.apiBaseUrl, window.location.origin).toString().replace(/\/$/, "");
  const internal = process.env.API_INTERNAL_URL?.trim().replace(/\/$/, "");
  const relative = config.apiBaseUrl.startsWith("/");
  if (internal) return internal + (relative ? config.apiBaseUrl : new URL(config.apiBaseUrl).pathname.replace(/\/$/, ""));
  if (relative) throw new ApiError(0, "API_NOT_CONFIGURED", "API_INTERNAL_URL must be set when NEXT_PUBLIC_API_BASE_URL is a path.");
  return config.apiBaseUrl;
}

function buildUrl(path: string, query?: Query): string {
  const url = new URL(apiBase() + path);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, String(value));
  }
  return url.toString();
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: options.responseType === "blob" ? "*/*" : "application/json" };
  if (options.body !== undefined && !options.form) headers["Content-Type"] = "application/json";
  if (method !== "GET" && csrfToken) headers["X-CSRF-Token"] = csrfToken;
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method,
      headers,
      body: options.form ?? (options.body === undefined ? undefined : JSON.stringify(options.body)),
      credentials: "include",
      signal: options.signal,
      next: options.next,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(0, "NETWORK_ERROR", "We couldn't reach PrepZentra. Check your connection and try again.");
  }

  if (response.status === 204) return undefined as T;
  if (response.ok && options.responseType === "blob") return (await response.blob()) as T;
  const data: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    const envelope = (data as ApiErrorBody | null)?.error;
    const retryAfter = Number(response.headers.get("Retry-After")) || undefined;
    throw new ApiError(
      response.status,
      envelope?.code ?? "HTTP_ERROR",
      envelope?.message ?? "Something went wrong. Please try again.",
      envelope?.correlation_id,
      envelope?.details,
      retryAfter,
    );
  }
  return data as T;
}
