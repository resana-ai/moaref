import type { NextRequest } from "next/server";
import { env } from "@/lib/env";

/**
 * `/api/v1/*` → moaref-api, for setups without the gateway in front (local compose, e2e). In
 * staging and production the HTTPRoute sends `/api` to the API before a request reaches Next.js.
 */
async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const target = new URL(`/v1/${path.map(encodeURIComponent).join("/")}`, env().API_INTERNAL_URL);
  target.search = request.nextUrl.search;
  const headers = new Headers();
  for (const name of [
    "content-type",
    "authorization",
    "x-resana-org",
    "accept-language",
    "idempotency-key",
    "if-match",
  ]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstream = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    cache: "no-store",
    redirect: "manual",
  });
  const out = new Headers();
  for (const name of ["content-type", "content-disposition", "cache-control", "etag", "location"]) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  return new Response(upstream.body, { status: upstream.status, headers: out });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
