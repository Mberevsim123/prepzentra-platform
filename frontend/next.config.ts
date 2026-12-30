import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV !== "production";

/** Origin of the FastAPI backend (the only place the browser may fetch data or images from). */
function apiOrigin(): string {
  try {
    return new URL(process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1").origin;
  } catch {
    return "";
  }
}

/**
 * Content-Security-Policy. Next.js injects small inline bootstrap scripts, so script-src needs 'unsafe-inline'
 * (move to per-request nonces via middleware when the deployment allows dynamic rendering of every page).
 * Paystack is reached by top-level navigation to its hosted checkout, so no Paystack script is loaded here.
 */
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: https://images.pexels.com ${apiOrigin()}`,
  "font-src 'self'",
  `connect-src 'self' ${apiOrigin()}${isDev ? " ws:" : ""}`,
  "frame-src 'none'",
  "frame-ancestors 'none'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  // Only when the API itself is on HTTPS; otherwise a local http:// API would be silently upgraded and fail.
  ...(!isDev && apiOrigin().startsWith("https:") ? ["upgrade-insecure-requests"] : []),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" }]),
];

const nextConfig: NextConfig = {
  // Self-contained server bundle for the container image (frontend/Dockerfile): no node_modules at runtime.
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  async headers() {
    return [
      { source: "/:path*", headers: securityHeaders },
      // Signed-in areas must never be cached by shared caches.
      { source: "/(account|admin|checkout|cart|practice/subjects|practice/sessions)(.*)", headers: [{ key: "Cache-Control", value: "private, no-store" }] },
    ];
  },
};

export default nextConfig;
