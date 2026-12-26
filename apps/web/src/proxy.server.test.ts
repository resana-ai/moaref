import "next/dist/server/node-environment-baseline";
import { adapter } from "next/dist/server/web/adapter";
import { getRelativeURL } from "next/dist/shared/lib/router/utils/relativize-url";
import { NextRequest, NextResponse } from "next/server";
import { describe, expect, it } from "vitest";
import config from "../next.config";
import proxy, { keepInternal } from "./proxy";

// Exercise both sides of the proxy. NextURL folds loopback to "localhost"
// but the standalone router compares the actual listening host in initURL.
async function resolveRoute(origin: string, path: string, options: { session?: boolean; rsc?: boolean } = {}) {
  const url = origin + path;
  const { response, waitUntil } = await adapter({
    handler: async (request) => proxy(request),
    page: "/proxy",
    skipProxyUrlNormalize: config.skipProxyUrlNormalize ?? false,
    request: {
      url,
      method: "GET",
      headers: {
        host: "moaref.example.test",
        ...(options.session !== false && { cookie: "moaref_session=sample" }),
        ...(options.rsc && { rsc: "1" }),
      },
      signal: new AbortController().signal,
    },
  });
  await waitUntil;
  const value = response.headers.get("x-middleware-rewrite") ?? response.headers.get("location");
  return value ? getRelativeURL(value, url) : null;
}

describe("proxy", () => {
  it.each(["127.0.0.1", "localhost", "[::1]", "0.0.0.0"])(
    "keeps Persian rendering and canonical redirects on the app for %s",
    async (host) => {
      const origin = `http://${host}:3000`;
      expect(await resolveRoute(origin, "/jobs?status=open")).toBe("/fa/jobs?status=open");
      expect(await resolveRoute(origin, "/members?q=abc&_rsc=test", { rsc: true })).toBe("/fa/members?q=abc&_rsc=test");
      expect(await resolveRoute(origin, "/fa/jobs?q=abc")).toBe("/jobs?q=abc");
      expect(await resolveRoute(origin, "/en/jobs")).toBeNull();
      expect(await resolveRoute(origin, "/jobs?q=abc", { session: false })).toBe(
        "/api/auth/login?returnTo=%2Fjobs%3Fq%3Dabc",
      );
    },
  );

  it("sends people without a session to sign-in and back", () => {
    for (const path of ["/referrals?status=hired", "/en/me/rewards", "/join/tok"]) {
      const response = proxy(new NextRequest(`http://localhost:3000${path}`));
      const location = new URL(response.headers.get("location") ?? "");
      expect(location.pathname).toBe("/api/auth/login");
      expect(location.searchParams.get("returnTo")).toBe(path);
    }
  });

  it("lets candidate pages and signed-in people through", () => {
    expect(proxy(new NextRequest("http://localhost:3000/apply/Ab3dE5fG")).headers.get("location")).toBeNull();
    const signedIn = new NextRequest("http://localhost:3000/referrals", { headers: { cookie: "moaref_session=t" } });
    expect(proxy(signedIn).headers.get("location")).toBeNull();
  });

  it("keeps locale rewrites inside the server", () => {
    const request = new NextRequest("http://0.0.0.0:3000/referrals");
    const response = NextResponse.next();
    response.headers.set("x-middleware-rewrite", "http://0.0.0.0:3000/fa/referrals?x=1");
    expect(keepInternal(response, request).headers.get("x-middleware-rewrite")).toBe(
      "http://0.0.0.0:3000/fa/referrals?x=1",
    );
    const other = NextResponse.next();
    other.headers.set("x-middleware-rewrite", "https://elsewhere.test/fa");
    expect(keepInternal(other, request).headers.get("x-middleware-rewrite")).toBe("https://elsewhere.test/fa");
  });
});
