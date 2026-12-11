/**
 * Same-origin API proxy: the website serves the backend at its own address (`/api/v1/...`) and forwards each
 * request to API_INTERNAL_URL (on Railway, the API's private-network address).
 *
 * Why: the session cookie is SameSite=Lax, so the browser only sends it when the website and the API are the same
 * site. Two platform addresses (e.g. two *.up.railway.app names) are different sites; serving the API through the
 * website makes every call first-party, with no change to the backend's cookie or CSRF protection.
 *
 * Bodies pass through byte for byte (Paystack webhook signatures stay valid), responses stream (agent answers,
 * PDF downloads), and every Set-Cookie header is kept.
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

// Hop-by-hop headers belong to one connection and must not be forwarded (RFC 9110 §7.6.1). Content-length and
// content-encoding are recomputed: fetch() already decompressed the upstream body.
const HOP_BY_HOP = new Set([
  "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding",
  "upgrade", "host", "content-length", "content-encoding",
]);

function upstreamBase(): string | null {
  const value = process.env.API_INTERNAL_URL?.trim();
  return value ? value.replace(/\/$/, "") : null;
}

async function proxy(request: NextRequest): Promise<Response> {
  const base = upstreamBase();
  if (!base) {
    return Response.json(
      { error: { code: "PROXY_NOT_CONFIGURED", message: "The website is not connected to the API (API_INTERNAL_URL is not set)." } },
      { status: 502 },
    );
  }
  const target = new URL(request.nextUrl.pathname + request.nextUrl.search, base);

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key)) headers.set(key, value);
  });
  // The platform's edge proxy sets X-Real-IP to the visitor's address and overwrites anything the visitor sent;
  // pass it on so the API rate-limits and audits the visitor, not this server (backend CLIENT_IP_HEADER=X-Real-IP).
  const visitor = request.headers.get("x-real-ip") ?? request.headers.get("x-forwarded-for")?.split(",")[0]?.trim();
  if (visitor) headers.set("x-real-ip", visitor);
  headers.set("x-forwarded-host", request.headers.get("host") ?? request.nextUrl.host);
  headers.set("x-forwarded-proto", request.nextUrl.protocol.replace(":", ""));

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
      signal: request.signal,
    });
  } catch {
    return Response.json(
      { error: { code: "API_UNREACHABLE", message: "We couldn't reach PrepZentra's servers. Please try again shortly." } },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key) && key !== "set-cookie") responseHeaders.set(key, value);
  });
  for (const cookie of upstream.headers.getSetCookie()) responseHeaders.append("set-cookie", cookie);

  return new Response(request.method === "HEAD" ? null : upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const HEAD = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = proxy;
