import { CardTitle } from "@resana/ui/card";
import { Sparkles } from "lucide-react";
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { renderUI } from "@/test/intl";
import en from "@/i18n/messages/en.json";
import fa from "@/i18n/messages/fa.json";

describe("Decorative signs in card headings", () => {
  it.each(["en", "fa"] as const)("renders one glyph without changing the heading name in %s", (locale) => {
    const title = (locale === "fa" ? fa : en).jobs.suggestions;
    const view = renderUI(
      <CardTitle as="h2" icon={<Sparkles aria-hidden />}>
        {title}
      </CardTitle>,
      locale,
    );
    const heading = view.getByRole("heading", { level: 2, name: title });
    expect(heading.querySelectorAll("svg")).toHaveLength(1);
    expect(heading.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("does not add a second automatic icon before an authored one", () => {
    const repeated: string[] = [];
    for (const file of readdirSync("src", { recursive: true, withFileTypes: true })) {
      if (!file.isFile() || !file.name.endsWith(".tsx") || file.name.includes(".test.")) continue;
      const path = join(file.parentPath, file.name);
      const text = readFileSync(path, "utf8");
      for (const heading of text.matchAll(/<CardTitle\b([^>]*)>\s*<[A-Z]\w*\s+([^<>]*)\/>/gu)) {
        const [, props, child] = heading;
        if (!/\bicon\s*=/u.test(props!) && /\baria-hidden\b/u.test(child!)) repeated.push(path);
      }
    }
    expect(repeated).toEqual([]);
  });
});
