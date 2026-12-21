// Next.js 16 renamed middleware.ts to proxy.ts: locale routing (next-intl) + a session gate.
import { type NextRequest, NextResponse } from "next/server";
import createMiddleware from "next-intl/middleware";
import { SESSION_COOKIE } from "./lib/constants";
import { routing } from "./i18n/routing";

const intl = createMiddleware(routing);

/**
 * Pages that need "Sign in with Resana" (paths without the locale prefix): the HR panel, the
 * employee portal and joining with an invite. Candidate pages (/apply, /i, /s) and terms are public.
 */
const PROTECTED =
  /^\/(dashboard|programs|jobs|campaigns|referrals|review-queue|appeals|rewards|payroll|members|reports|activity|settings|me|leaderboard|join)(\/|$)/;

/**
 * Preserve the raw listening origin for same-site locale rewrites. The router compares with
 * request.url, while nextUrl aliases IPv4 and IPv6 loopback addresses to localhost.
 * Never build an origin from the incoming Host or X-Forwarded-Host header.
 */
export function keepInternal(response: NextResponse, request: NextRequest): NextResponse {
  const target = response.headers.get("x-middleware-rewrite");
  if (target) {
    const original = new URL(request.url);
    const proxyOrigin = new URL(request.nextUrl.origin);
    const url = new URL(target, original);
    const numericLoopback = original.hostname === "[::1]" || /^127(?:\.\d{1,3}){3}$/.test(original.hostname);
    const aliased =
      numericLoopback &&
      proxyOrigin.hostname === "localhost" &&
      proxyOrigin.port === original.port &&
      proxyOrigin.protocol === original.protocol;
    if (url.origin === original.origin || (aliased && url.origin === proxyOrigin.origin)) {
      const destination = aliased ? original : proxyOrigin;
      destination.pathname = url.pathname;
      destination.search = url.search;
      response.headers.set("x-middleware-rewrite", destination.href);
    }
  }
  return response;
}

export default function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const bare = pathname.replace(/^\/(fa|en)(?=\/|$)/, "") || "/";
  // Private headers are supplied here, never taken from the browser. A stale
  // access cookie can survive until the API handles a nested page request.
  request.headers.delete("x-resana-return-to");
  if (PROTECTED.test(bare)) {
    const query = new URLSearchParams(search);
    query.delete("_rsc");
    const destination = pathname + (query.size ? "?" + query.toString() : "");
    if (!request.cookies.has(SESSION_COOKIE)) {
      const login = new URL("/api/auth/login", request.url);
      login.searchParams.set("returnTo", destination);
      // Never replay a submitted form on the sign-in endpoint.
      return NextResponse.redirect(login, request.method === "GET" || request.method === "HEAD" ? 307 : 303);
    }
    request.headers.set("x-resana-return-to", destination);
  }
  return keepInternal(intl(request), request);
}

export const config = {
  matcher: ["/", "/((?!api|_next|_vercel|.*\\..*).*)"],
};
