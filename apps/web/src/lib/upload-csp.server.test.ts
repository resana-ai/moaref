import { afterEach, expect, it, vi } from "vitest";

async function candidatePolicies(origin: string | undefined) {
  vi.stubEnv("UPLOAD_ORIGIN", origin);
  vi.resetModules();
  const { default: config } = await import("../../next.config");
  const rules = await config.headers!();
  // the first rule is the whole site's; the later ones replace it on candidate pages
  const pages = rules.filter((rule) => rule.source !== "/:path*");
  return pages.flatMap((rule) =>
    rule.headers.filter(({ key }) => key === "Content-Security-Policy").map(({ value }) => value),
  );
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

it("allows the browser-facing Core origin for résumé PUTs on localized candidate pages", async () => {
  const policies = await candidatePolicies("https://identity.example.test:8443/");
  expect(policies).toHaveLength(6);
  for (const policy of policies) {
    expect(policy.split("; ")).toContain("connect-src 'self' https://identity.example.test:8443");
  }
});

it("restricts uploads to the current site when a separate file host is absent", async () => {
  const policies = await candidatePolicies(undefined);
  expect(policies[0]?.split("; ")).toContain("connect-src 'self'");
});

it.each(["https://*.example.test", "https://person@example.test", "data:text/plain,sample"])(
  "rejects an unsafe upload host: %s",
  async (origin) => {
    await expect(candidatePolicies(origin)).rejects.toThrow(/UPLOAD_ORIGIN/);
  },
);
