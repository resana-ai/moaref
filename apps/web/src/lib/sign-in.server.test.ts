import { NextRequest } from "next/server";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const DISCOVERY = {
  issuer: "http://core.test",
  authorization_endpoint: "http://core.test/oauth/authorize",
  token_endpoint: "http://core.test/oauth/token",
};
const LOGIN = "http://localhost:3000/api/auth/login";

const privatePage = "/apply/qa-private?job=demo&s=code%2Bone#application";

it.each([
  [`/en${privatePage}`, "en"],
  [privatePage, "fa"],
  ["/en#help", "en"],
  ["/engineers?lang=en", "fa"],
])("keeps %s local across sign-in and requests only the page language", async (returnTo, locale) => {
  const issuer = vi.fn(async (url: string | URL, init?: RequestInit) => {
    if (String(url).includes("well-known")) return Response.json(DISCOVERY);
    if (init?.method === "POST") return Response.json({ access_token: "qa.e30.local", expires_in: 900 });
    return Response.json({ org_id: null, orgs: [] });
  });
  vi.stubGlobal("fetch", issuer);
  const { GET: login } = await import("@/app/api/auth/login/route");
  const { GET: callback } = await import("@/app/api/auth/callback/route");
  const { OIDC_COOKIE } = await import("@/lib/constants");
  const origin = new URL(LOGIN).origin;
  const entry = new URL("/api/auth/login", origin);
  entry.searchParams.set("returnTo", returnTo);
  const response = await login(new NextRequest(entry));
  const provider = new URL(response.headers.get("location") ?? "");
  expect(provider.searchParams.get("ui_locales")).toBe(locale);
  expect(provider.searchParams.get("redirect_uri")).toBe(origin + "/api/auth/callback");
  expect(provider.searchParams.get("code_challenge_method")).toBe("S256");
  expect(provider.searchParams.has("returnTo")).toBe(false);
  expect(provider.href).not.toContain("qa-private");
  expect(response.headers.get("referrer-policy")).toBe("no-referrer");
  expect(response.headers.get("cache-control")).toContain("no-store");
  const pending = response.cookies.get(OIDC_COOKIE);
  expect(pending?.httpOnly).toBe(true);
  const back = new URL("/api/auth/callback", origin);
  back.searchParams.set("state", provider.searchParams.get("state") ?? "");
  back.searchParams.set("code", "qa");
  const done = await callback(
    new NextRequest(back, {
      headers: { cookie: `${OIDC_COOKIE}=${pending?.value}` },
    }),
  );
  expect(done.headers.get("location")).toBe(origin + returnTo);
  expect(issuer.mock.calls.some(([url, init]) => (String(url) + String(init?.body)).includes("qa-private"))).toBe(
    false,
  );
});

it("offers a fresh local retry after discovery and exchange failures", async () => {
  const issuer = vi.fn(async (url: string | URL) =>
    String(url).includes("well-known") ? Response.json(DISCOVERY) : new Response(null, { status: 503 }),
  );
  issuer.mockResolvedValueOnce(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", issuer);
  const { GET: login } = await import("@/app/api/auth/login/route");
  const { GET: callback } = await import("@/app/api/auth/callback/route");
  const { OIDC_COOKIE } = await import("@/lib/constants");
  const { unseal } = await import("@/lib/oidc");
  const origin = new URL(LOGIN).origin;
  const entry = new URL("/api/auth/login", origin);
  const page = "/en" + privatePage;
  entry.searchParams.set("returnTo", page);
  const offline = await login(new NextRequest(entry));
  expect(offline.headers.get("location")).toBe(origin + "/en?auth=failed");
  const name = OIDC_COOKIE + "_retry";
  const saved = offline.cookies.get(name);
  expect(saved).toMatchObject({ httpOnly: true, maxAge: 300, path: "/api/auth/login", sameSite: "lax" });
  const retry = (value?: string) =>
    login(
      new NextRequest(origin + "/api/auth/login?retry=en", {
        headers: { cookie: `${name}=${value}` },
      }),
    );
  const next = await retry(saved?.value);
  expect(next.cookies.get(name)?.value).toBe("");
  const auth = new URL(next.headers.get("location") ?? "");
  expect(auth.searchParams.get("ui_locales")).toBe("en");
  expect(auth.href).not.toContain("qa-private");
  const pending = next.cookies.get(OIDC_COOKIE)?.value;
  expect(await unseal(pending)).toMatchObject({ returnTo: page });
  const back = new URL("/api/auth/callback", origin);
  back.searchParams.set("state", auth.searchParams.get("state") ?? "");
  back.searchParams.set("code", "test");
  const interrupted = await callback(new NextRequest(back, { headers: { cookie: `${OIDC_COOKIE}=${pending}` } }));
  expect(interrupted.headers.get("location")).toBe(origin + "/en?auth=failed");
  const final = await retry(interrupted.cookies.get(name)?.value);
  const fresh = new URL(final.headers.get("location") ?? "");
  expect(fresh.searchParams.get("state")).not.toBe(auth.searchParams.get("state"));
  expect(fresh.searchParams.get("code_challenge")).not.toBe(auth.searchParams.get("code_challenge"));
  expect(await unseal(final.cookies.get(OIDC_COOKIE)?.value)).toMatchObject({ returnTo: page });
});

it("ignores expired retry cookies and honors a new request or a language switch", async () => {
  const { OIDC_COOKIE } = await import("@/lib/constants");
  const { seal } = await import("@/lib/oidc");
  const { loginDestination } = await import("@/lib/sign-in-retry");
  const resume = "/en" + privatePage;
  const read = async (params: string, until: number) => {
    const cookie = OIDC_COOKIE + "_retry=" + (await seal({ resume, until }));
    return loginDestination(new NextRequest("http://site.test/api/auth/login?" + params, { headers: { cookie } }));
  };
  expect(await read("retry=en", 1)).not.toContain("qa-private");
  expect(await read("retry=fa", Date.now() + 60_000)).toBe(privatePage);
  expect(await read("returnTo=/en/fresh", Date.now() + 60_000)).toBe("/en/fresh");
});

it("preserves English on a fragment-only return and rejects authority-style paths", async () => {
  const { signInFailed, safeReturnTo } = await import("@/lib/oidc");
  expect(signInFailed("/en#help").pathname).toBe("/en");
  expect(safeReturnTo("//own.invalid/en")).toBe(safeReturnTo(null));
});

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("APP_URL", "http://localhost:3000");
  vi.stubEnv("OIDC_ISSUER", "http://core.test");
  vi.stubEnv("SESSION_SECRET", "test-session-secret-test-session-secret");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

const go = (response: Response) => response.headers.get("location");

it("lands on a readable page while Core is down, and asks Core again for the next person", async () => {
  const core = vi.fn(async (): Promise<Response> => Promise.reject(new TypeError("fetch failed")));
  vi.stubGlobal("fetch", core);
  const { GET: login } = await import("@/app/api/auth/login/route");
  expect(go(await login(new NextRequest(LOGIN)))).toBe("http://localhost:3000/?auth=failed");
  expect(go(await login(new NextRequest(`${LOGIN}?returnTo=/en/x`)))).toBe("http://localhost:3000/en?auth=failed");
  core.mockResolvedValue(Response.json(DISCOVERY));
  expect(go(await login(new NextRequest(LOGIN)))).toMatch(/^http:\/\/core\.test\/oauth\/authorize\?/);
});

it("keeps an interrupted session local when a successful HTTP response has no usable token", async () => {
  const { seal } = await import("./oidc");
  const { OIDC_COOKIE, SESSION_COOKIE } = await import("./constants");
  const { GET: callback } = await import("@/app/api/auth/callback/route");
  const pending = await seal({ state: "s", verifier: "v", returnTo: "/en" + privatePage });
  const cookie = OIDC_COOKIE + "=" + pending;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      String(url).includes("well-known")
        ? Response.json(DISCOVERY)
        : Response.json({ access_token: "", expires_in: -5 }),
    ),
  );
  const response = await callback(
    new NextRequest("http://localhost:3000/api/auth/callback?code=c&state=s", {
      headers: { cookie },
    }),
  );
  expect(response.cookies.has(SESSION_COOKIE)).toBe(false);
  expect(response.cookies.get(OIDC_COOKIE + "_retry")?.httpOnly).toBe(true);
  expect(response.headers.get("location")).toBe("http://localhost:3000/en?auth=failed");
});

it("says so when the code cannot be exchanged", async () => {
  const { seal } = await import("./oidc");
  const cookie = `moaref_oidc=${await seal({ state: "s", verifier: "v", returnTo: "/x" })}`;
  const { GET: callback } = await import("@/app/api/auth/callback/route");
  const back = () =>
    callback(new NextRequest("http://localhost:3000/api/auth/callback?code=c&state=s", { headers: { cookie } }));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      String(url).includes("well-known") ? Response.json(DISCOVERY) : Promise.reject(new TypeError("fetch failed")),
    ),
  );
  expect(go(await back())).toBe("http://localhost:3000/?auth=failed");
});

it("does not run in production with the development secret", async () => {
  const { checkProduction } = await import("./production");
  const live = { NODE_ENV: "production", APP_URL: "https://product.example" };
  expect(() => checkProduction(live)).toThrow("SESSION_SECRET");
  expect(() => checkProduction({ ...live, SESSION_SECRET: "dev-only-session-secret-change-me-000000" })).toThrow(
    "SESSION_SECRET",
  );
  expect(() => checkProduction({ ...live, SESSION_SECRET: "k9".repeat(20) })).not.toThrow();
  expect(() => checkProduction({ NODE_ENV: "production", APP_URL: "http://localhost:3000" })).not.toThrow();
});
