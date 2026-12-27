import { afterAll, beforeAll, describe, expect, it } from "vitest";

/**
 * The sign-in flow itself (discovery, the redirect to Resana Core, the code exchange, logout) runs
 * against real Core in e2e/; these are its pure helpers. env() reads the configuration once, so it
 * is set before the module is first imported.
 */
const CONFIG = {
  SESSION_SECRET: "test-session-secret-test-session-secret",
  OIDC_ISSUER: "http://core:8080",
  OIDC_PUBLIC_ISSUER: "http://localhost:8080",
};
const before: Record<string, string | undefined> = {};

beforeAll(() => {
  for (const [name, value] of Object.entries(CONFIG)) {
    before[name] = process.env[name];
    process.env[name] = value;
  }
});

afterAll(() => {
  for (const [name, value] of Object.entries(before)) {
    if (value === undefined) delete process.env[name];
    else process.env[name] = value;
  }
});

describe("oidc helpers", () => {
  it("only allows same-origin relative return paths", async () => {
    const { safeReturnTo } = await import("./oidc");
    expect(safeReturnTo("/dashboard?x=1")).toBe("/dashboard?x=1");
    expect(safeReturnTo("https://evil.test")).toBe("/dashboard");
    expect(safeReturnTo("//evil.test")).toBe("/dashboard");
    expect(safeReturnTo("/\\evil.test")).toBe("/dashboard");
    for (const bad of ["/\t/evil.test", "/\n/evil.test", "/\r/evil.test", "/\t\\evil.test", "/a\\b"]) {
      expect(safeReturnTo(bad)).toBe("/dashboard");
    }
    expect(safeReturnTo(null)).toBe("/dashboard");
  });

  it("signs and verifies cookie payloads", async () => {
    const { seal, unseal } = await import("./oidc");
    const sealed = await seal({ state: "s1", verifier: "v1" });
    expect(await unseal(sealed)).toEqual({ state: "s1", verifier: "v1" });
    const [payload] = sealed.split(".");
    expect(await unseal(`${payload}.AAAA`)).toBeNull();
    expect(await unseal(undefined)).toBeNull();
    expect(await unseal("garbage")).toBeNull();
  });

  it("builds an RFC 7636 S256 challenge", async () => {
    const { pkceChallenge, randomToken } = await import("./oidc");
    // RFC 7636 appendix B test vector
    expect(await pkceChallenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")).toBe(
      "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",
    );
    expect(randomToken()).toMatch(/^[\w-]{43}$/);
  });

  it("rewrites in-cluster issuer URLs for the browser", async () => {
    const { publicUrl } = await import("./oidc");
    expect(publicUrl("http://core:8080/oauth/authorize?x=1")).toBe("http://localhost:8080/oauth/authorize?x=1");
    expect(publicUrl("https://other.test/a")).toBe("https://other.test/a");
  });

  it("rewrites the browser-facing token endpoint for the server's own call", async () => {
    const { serverUrl } = await import("./oidc");
    expect(serverUrl("http://localhost:8080/oauth/token")).toBe("http://core:8080/oauth/token");
    expect(serverUrl("https://other.test/a")).toBe("https://other.test/a");
  });
});
