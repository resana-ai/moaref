import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/headers", () => ({
  cookies: async () => ({ get: (name: string) => (name === "moaref_session" ? { value: "token-1" } : undefined) }),
}));
vi.mock("@/lib/session", () => ({ getMe: async () => ({ org_id: "org_1" }) }));

import { askHref, CopilotInsights, sanitize } from "@/components/copilot-insights";

const BRIEFING = {
  headline: "Two new hires start next week.",
  items: [
    {
      title: "Finish Arman's documents",
      detail: "His ID card is missing.",
      goal: "Remind Arman to upload his ID card",
    },
    { title: "", detail: "no title", goal: "skipped" },
  ],
};

describe("CopilotInsights", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("keeps only complete suggestions", () => {
    const clean = sanitize(BRIEFING);
    expect(clean?.items).toHaveLength(1);
    expect(sanitize({ headline: "", items: [] })).toBeNull();
    expect(sanitize("nope")).toBeNull();
  });

  it("builds the link that hands a suggestion to the copilot", () => {
    expect(askHref("https://core.example.com/copilot", "moaref", "en", "Who starts?")).toBe(
      "https://core.example.com/copilot?from=moaref&lang=en",
    );
  });

  it("asks Core for this product's briefing as the person and lists the next steps", async () => {
    vi.stubEnv("RESANA_COPILOT_URL", "https://core.example.com/copilot");
    vi.stubEnv("RESANA_CORE_URL", "https://core.example.com");
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(BRIEFING), { status: 200 }));
    vi.stubGlobal("fetch", fetcher);
    render((await CopilotInsights({ product: "moaref", locale: "en" }))!);
    const [url, init] = fetcher.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://core.example.com/platform/v1/copilot/briefing?product=moaref&locale=en");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer token-1");
    expect((init.headers as Record<string, string>)["X-Resana-Org"]).toBe("org_1");
    expect(screen.getByRole("heading", { name: "Copilot briefing" })).toBeTruthy();
    expect(screen.getByText("Two new hires start next week.")).toBeTruthy();
    const link = screen.getByRole("link", { name: /Finish Arman's documents/ });
    expect(link.getAttribute("href")).not.toContain("goal=");
  });

  it("stays away outside the stack or when Core has nothing to say", async () => {
    expect(await CopilotInsights({ product: "moaref", locale: "fa" })).toBeNull();
    vi.stubEnv("RESANA_COPILOT_URL", "https://core.example.com/copilot");
    vi.stubEnv("RESANA_CORE_URL", "https://core.example.com");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 503 })));
    expect(await CopilotInsights({ product: "moaref", locale: "fa" })).toBeNull();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("timeout")));
    expect(await CopilotInsights({ product: "moaref", locale: "fa" })).toBeNull();
  });
});
