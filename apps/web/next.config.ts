import path from "node:path";
import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

function uploadOrigin(raw: string | undefined): string {
  if (!raw) return "";
  const url = new URL(raw);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.hostname.includes("*")) {
    throw new Error("UPLOAD_ORIGIN must identify a single HTTP(S) host without credentials");
  }
  return url.origin;
}

/** Same-origin only; uploads go to Core's file host (UPLOAD_ORIGIN) or the dev proxy. */
const CANDIDATE_CSP = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self'",
  `connect-src 'self' ${uploadOrigin(process.env.UPLOAD_ORIGIN)}`.trim(),
  "frame-ancestors 'none'",
  "form-action 'self'",
  "base-uri 'self'",
  "object-src 'none'",
].join("; ");

const config: NextConfig = {
  output: "standalone", // small runtime image
  // Preserve the listening origin for locale rewrites. NextURL converts numeric
  // loopback to localhost, which the standalone router treats as another site.
  skipProxyUrlNormalize: true,
  outputFileTracingRoot: path.join(import.meta.dirname, "../.."),
  transpilePackages: ["@resana/ui"],
  reactCompiler: true,
  cacheComponents: true,
  partialPrefetching: true,
  typedRoutes: true,
  poweredByHeader: false,
  images: { formats: ["image/avif", "image/webp"] },
  async headers() {
    // Candidate pages: no third-party code at all, and nothing with candidate data is cached.
    const candidate = [
      { key: "Content-Security-Policy", value: CANDIDATE_CSP },
      { key: "Cache-Control", value: "no-store" },
    ];
    return [
      // first: the stricter candidate policy below replaces it on candidate pages
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: "frame-ancestors 'none'; object-src 'none'; base-uri 'self'" },
        ],
      },
      ...["/i/:path*", "/s/:path*", "/en/i/:path*", "/en/s/:path*"].map((source) => ({ source, headers: candidate })),
      ...["/apply/:path*", "/en/apply/:path*"].map((source) => ({
        source,
        headers: [{ key: "Content-Security-Policy", value: CANDIDATE_CSP }],
      })),
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=()" },
          { key: "X-Frame-Options", value: "DENY" },
        ],
      },
    ];
  },
};

export default withNextIntl(config);
